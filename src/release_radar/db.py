from __future__ import annotations

import contextlib
import json
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any

import psycopg2
from psycopg2.extras import Json, RealDictCursor

from .dedupe import backfill_work_keys
from .migrations import apply_migrations
from .models import ReleaseAnalysis, ReleaseCandidate


def get_connection(dsn: str) -> psycopg2.extensions.connection:
    conn = psycopg2.connect(dsn, connect_timeout=10)
    conn.autocommit = False
    return conn


def ensure_connection(
    conn: psycopg2.extensions.connection, dsn: str
) -> psycopg2.extensions.connection:
    """Garante uma conexao viva, reconectando se o Postgres derrubou a sessao.

    O pipeline fica minutos em chamadas externas (LLM/yt-dlp) entre um comando
    SQL e outro. Postgres com ``idle_in_transaction_session_timeout`` encerra a
    sessao nesse intervalo; sem reconectar, o item seguinte falha em cascata.
    """
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        conn.commit()
        return conn
    except psycopg2.Error:
        with contextlib.suppress(psycopg2.Error):
            conn.close()
        return get_connection(dsn)


def init_db(dsn: str) -> None:
    conn = get_connection(dsn)
    try:
        apply_migrations(conn)
        backfill_work_keys(conn)
    finally:
        conn.close()


def get_item(conn: psycopg2.extensions.connection, external_id: str) -> dict[str, Any] | None:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM release_items WHERE external_id = %s", (external_id,))
        row = cur.fetchone()
    # O SELECT abre transacao. Fechar aqui evita idle-in-transaction enquanto o
    # chamador baixa/transcreve/analisa o proximo item.
    conn.commit()
    return dict(row) if row else None


def reserve_candidate(
    conn: psycopg2.extensions.connection,
    candidate: ReleaseCandidate,
    content_hash: str,
    work_keys: Sequence[str] = (),
) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO release_items
                (external_id, source, content_hash, title, url, channel, category, duration,
                 upload_date, thumbnail, description, work_key, work_keys)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                candidate.external_id,
                candidate.source,
                content_hash,
                candidate.title,
                candidate.url,
                candidate.channel,
                candidate.category,
                candidate.duration,
                candidate.upload_date,
                candidate.thumbnail,
                candidate.description,
                work_keys[0] if work_keys else None,
                list(work_keys),
            ),
        )
        inserted = cur.rowcount == 1
    conn.commit()
    return inserted


def save_analysis(
    conn: psycopg2.extensions.connection,
    candidate: ReleaseCandidate,
    transcript: str,
    analysis: ReleaseAnalysis,
    work_keys: Sequence[str] = (),
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE release_items
            SET work_key = COALESCE(%s, work_key),
                work_keys = (SELECT COALESCE(array_agg(DISTINCT key), '{}')
                             FROM unnest(work_keys || %s::text[]) AS key),
                transcript = %s,
                analysis = %s,
                analysis_summary = %s,
                is_release_signal = %s,
                status = %s,
                updated_at = NOW()
            WHERE external_id = %s
            """,
            (
                work_keys[0] if work_keys else None,
                list(work_keys),
                transcript,
                Json(analysis_to_json(analysis)),
                analysis.summary,
                analysis.is_release_signal,
                "analyzed" if analysis.is_release_signal else "skipped",
                candidate.external_id,
            ),
        )
        event_type = "analysis_saved" if analysis.is_release_signal else "analysis_skipped"
        cur.execute(
            "INSERT INTO release_events (external_id, event_type, detail) VALUES (%s, %s, %s)",
            (candidate.external_id, event_type, Json({"confidence": analysis.confidence})),
        )
    conn.commit()


def mark_posted(conn: psycopg2.extensions.connection, external_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE release_items
            SET status = 'posted', posted_at = NOW(), updated_at = NOW()
            WHERE external_id = %s
            """,
            (external_id,),
        )
        cur.execute(
            "INSERT INTO release_events (external_id, event_type) VALUES (%s, 'telegram_posted')",
            (external_id,),
        )
    conn.commit()


def mark_pending_delivery(
    conn: psycopg2.extensions.connection, external_id: str, reason: str, attempted: bool
) -> int:
    """Poe o item na fila de entrega e devolve quantas tentativas reais ja houve."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE release_items
            SET status = 'pending_delivery', delivery_error = %s,
                delivery_attempts = delivery_attempts + %s, updated_at = NOW()
            WHERE external_id = %s
            RETURNING delivery_attempts
            """,
            (reason[:300], 1 if attempted else 0, external_id),
        )
        row = cur.fetchone()
        cur.execute(
            "INSERT INTO release_events (external_id, event_type, detail) "
            "VALUES (%s, 'delivery_pending', %s)",
            (external_id, Json({"reason": reason[:300]})),
        )
    conn.commit()
    return int(row[0]) if row else 0


def pending_deliveries(
    conn: psycopg2.extensions.connection, limit: int = 20
) -> list[dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT external_id, source, title, url, channel, category, duration, upload_date,
                   thumbnail, description, analysis, delivery_attempts, delivery_error,
                   updated_at
            FROM release_items
            WHERE status = 'pending_delivery'
               OR (status = 'delivering' AND updated_at < NOW() - INTERVAL '10 minutes')
            ORDER BY updated_at ASC, id ASC LIMIT %s
            """,
            (limit,),
        )
        rows = [dict(row) for row in cur.fetchall()]
    conn.commit()
    return rows


def claim_delivery(conn: psycopg2.extensions.connection, external_id: str) -> bool:
    """Reserva o item para envio; False se outra rodada (ou o painel) ja o pegou.

    Um 'delivering' abandonado (processo morto no meio do envio) volta a valer
    depois de 10 minutos em `pending_deliveries`.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE release_items SET status = 'delivering', updated_at = NOW()
            WHERE external_id = %s AND (status = 'pending_delivery'
                OR (status = 'delivering' AND updated_at < NOW() - INTERVAL '10 minutes'))
            """,
            (external_id,),
        )
        claimed = cur.rowcount == 1
    conn.commit()
    return claimed


def save_run(
    conn: psycopg2.extensions.connection,
    started_at: datetime,
    dry_run: bool,
    stats: dict[str, Any],
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO radar_runs (started_at, dry_run, stats) VALUES (%s, %s, %s)",
            (started_at, dry_run, Json(stats)),
        )
    conn.commit()


def recent_runs(conn: psycopg2.extensions.connection, limit: int = 30) -> list[dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, started_at, finished_at, dry_run, stats FROM radar_runs "
            "ORDER BY finished_at DESC, id DESC LIMIT %s",
            (limit,),
        )
        rows = [dict(row) for row in cur.fetchall()]
    conn.commit()
    return rows


def mark_skipped(conn: psycopg2.extensions.connection, external_id: str, reason: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE release_items SET status = 'skipped', skipped_reason = %s, "
            "updated_at = NOW() WHERE external_id = %s",
            (reason, external_id),
        )
        cur.execute(
            "INSERT INTO release_events (external_id, event_type, detail) "
            "VALUES (%s, 'release_skipped', %s)",
            (external_id, Json({"reason": reason})),
        )
    conn.commit()


def mark_failed(
    conn: psycopg2.extensions.connection,
    external_id: str,
    reason: str,
    detail: dict[str, Any] | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE release_items
            SET status = 'failed', skipped_reason = %s, updated_at = NOW()
            WHERE external_id = %s
            """,
            (reason[:500], external_id),
        )
        cur.execute(
            "INSERT INTO release_events (external_id, event_type, detail) VALUES (%s, %s, %s)",
            (external_id, "failed", Json(detail or {"reason": reason})),
        )
    conn.commit()


def analysis_to_json(analysis: ReleaseAnalysis) -> dict[str, Any]:
    canonical = asdict(analysis)
    canonical.pop("raw")
    return json.loads(json.dumps({**analysis.raw, **canonical}, default=str))
