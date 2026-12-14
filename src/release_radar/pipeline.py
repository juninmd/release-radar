from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import psycopg2

from .analyzer import analysis_from_json, analyze_release
from .config import Settings
from .db import (
    claim_delivery,
    ensure_connection,
    get_connection,
    get_item,
    init_db,
    mark_failed,
    mark_pending_delivery,
    mark_posted,
    mark_skipped,
    pending_deliveries,
    reserve_candidate,
    save_analysis,
    save_run,
)
from .dedupe import analysis_keys, candidate_keys, merge_keys, work_already_posted
from .fingerprint import content_hash
from .links import link_kind
from .logging_setup import configure_logging
from .models import ReleaseCandidate
from .release_policy import already_released, confirmed_upcoming, is_not_trailer
from .resilience import CircuitBreaker
from .settings_store import effective_settings, read_overrides
from .sources import discover_extra_sources
from .telegram_bot import TelegramPublisher
from .transcriber import transcribe_audio
from .work_identity import classify_video_title
from .youtube import download_audio, enrich_candidate, get_channel_candidates

logger = logging.getLogger(__name__)

YOUTUBE_SOURCE = "youtube"
# Depois disso o item sai da fila como 'failed', para nao insistir para sempre.
MAX_DELIVERY_ATTEMPTS = 5
DELIVERY_BATCH = 20


@dataclass
class RunStats:
    discovered: int = 0
    reserved: int = 0
    analyzed: int = 0
    posted: int = 0
    skipped_existing: int = 0
    skipped_not_release: int = 0
    skipped_released: int = 0
    skipped_unconfirmed: int = 0
    skipped_clip: int = 0
    skipped_duplicate: int = 0
    failed: int = 0
    # Fila de entrega: aprovados que nao chegaram ao Telegram nesta rodada, tentativas
    # reais que falharam, pendentes de rodadas anteriores entregues agora e os que
    # perderam a validade (a estreia chegou antes da entrega).
    delivery_pending: int = 0
    delivery_failed: int = 0
    redelivered: int = 0
    delivery_expired: int = 0
    # Observabilidade: onde a rodada gastou tempo e qual fonte esta falhando.
    candidates_by_source: dict[str, int] = field(default_factory=dict)
    source_errors: dict[str, int] = field(default_factory=dict)
    transcribed: int = 0
    transcription_failed: int = 0
    llm_seconds: float = 0.0
    duration_seconds: float = 0.0
    aborted: str = ""

    def record_source_error(self, source: str, exc: Exception | None = None) -> None:
        self.source_errors[source] = self.source_errors.get(source, 0) + 1


__all__ = [
    "RunStats",
    "configure_logging",
    "deliver_pending",
    "retry_deliveries_sync",
    "discover",
    "run_pipeline",
    "run_sync",
]


async def run_pipeline(
    settings: Settings,
    limit: int | None = None,
    dry_run: bool = False,
    dsn: str | None = None,
) -> RunStats:
    target = dsn or settings.postgres_dsn
    init_db(target)
    conn = get_connection(target)
    try:
        settings = effective_settings(settings, read_overrides(conn))
    except Exception:
        logger.exception("Failed to load settings overrides; using environment values")
        conn.rollback()
    publisher = TelegramPublisher(settings.telegram_bot_token, settings.telegram_chat_id)
    stats = RunStats()
    started = time.monotonic()
    started_at = datetime.now(UTC).replace(tzinfo=None)
    max_items = limit or settings.max_items_per_run
    # Servicos externos fora do ar: depois de falhas seguidas, para de gastar timeout por item.
    llm_breaker = CircuitBreaker("llm", threshold=3, cooldown=300.0)
    whisper_breaker = CircuitBreaker("transcription", threshold=3, cooldown=300.0)
    try:
        if not dry_run:
            try:
                await deliver_pending(conn, publisher, stats)
            except psycopg2.Error:
                logger.exception("Could not retry pending deliveries; continuing the run")
                conn = ensure_connection(conn, target)
        candidates = discover(settings, stats)
        stats.discovered = len(candidates)
        for candidate in candidates:
            stats.candidates_by_source[candidate.source] = (
                stats.candidates_by_source.get(candidate.source, 0) + 1
            )
        logger.info("Discovered %s candidates", stats.discovered)
        for candidate in candidates:
            if stats.analyzed >= max_items:
                break
            # O item anterior pode ter passado minutos em LLM/yt-dlp; se o
            # Postgres derrubou a sessao (idle-in-transaction), reconecta antes
            # de tocar no banco de novo.
            conn = ensure_connection(conn, target)
            if llm_breaker.is_open:
                stats.aborted = "llm_unavailable"
                logger.error("LLM unavailable; stopping the run to avoid burning candidates")
                break
            # Antes do enrich: evita uma ida ao yt-dlp para um item que ja conhecemos.
            if get_item(conn, candidate.external_id):
                stats.skipped_existing += 1
                continue
            enriched = (
                enrich_candidate(candidate, settings.yt_dlp_opts)
                if candidate.source == YOUTUBE_SOURCE
                else candidate
            )
            fingerprint = content_hash(enriched.title, enriched.channel, enriched.description)
            keys = candidate_keys(enriched)
            if not dry_run and not reserve_candidate(conn, enriched, fingerprint, keys):
                stats.skipped_existing += 1
                continue
            if not dry_run:
                stats.reserved += 1
            is_video = link_kind(enriched.url, enriched.source) == "video"
            # Gates baratos antes de baixar audio/transcrever/chamar a LLM.
            if is_video and classify_video_title(enriched.title) == "clip":
                skip(conn, dry_run, enriched.external_id, "Clipe ou comentario, nao trailer")
                stats.skipped_clip += 1
                continue
            if work_already_posted(conn, keys):
                skip(conn, dry_run, enriched.external_id, "Trailer desta obra ja publicado")
                stats.skipped_duplicate += 1
                continue
            try:
                transcript = maybe_transcribe(settings, enriched, whisper_breaker, stats)
                llm_started = time.monotonic()
                try:
                    analysis = analyze_release(
                        candidate=enriched,
                        transcript=transcript,
                        base_url=settings.llm_base_url,
                        api_key=settings.llm_api_key,
                        model=settings.llm_model,
                        timeout=settings.llm_timeout,
                    )
                except Exception:
                    llm_breaker.record_failure()
                    raise
                finally:
                    stats.llm_seconds += time.monotonic() - llm_started
                llm_breaker.record_success()
                work_keys = analysis_keys(enriched, analysis)
                if not dry_run:
                    save_analysis(conn, enriched, transcript, analysis, merge_keys(work_keys, keys))
                stats.analyzed += 1
                if already_released(analysis):
                    if not dry_run:
                        mark_skipped(conn, enriched.external_id, "Obra ja lancada")
                    stats.skipped_released += 1
                    continue
                if not analysis.is_release_signal:
                    stats.skipped_not_release += 1
                    continue
                if is_video and is_not_trailer(analysis):
                    skip(conn, dry_run, enriched.external_id, "Clipe ou comentario, nao trailer")
                    stats.skipped_clip += 1
                    continue
                if not confirmed_upcoming(analysis):
                    if not dry_run:
                        mark_skipped(conn, enriched.external_id, "Estreia futura nao confirmada")
                    stats.skipped_unconfirmed += 1
                    continue
                if work_already_posted(conn, [*keys, *work_keys]):
                    skip(conn, dry_run, enriched.external_id, "Trailer desta obra ja publicado")
                    stats.skipped_duplicate += 1
                    continue
                if dry_run:
                    logger.info("Dry-run would post: %s", enriched.title)
                    continue
                if await publisher.publish(enriched, analysis):
                    mark_posted(conn, enriched.external_id)
                    stats.posted += 1
                else:
                    queue_delivery(conn, publisher, enriched.external_id, stats)
            except Exception as exc:
                stats.failed += 1
                logger.exception("Failed processing %s", enriched.external_id)
                if not dry_run:
                    try:
                        mark_failed(conn, enriched.external_id, str(exc), {"title": enriched.title})
                    except psycopg2.Error:
                        # O erro original pode ter derrubado a conexao. Registrar
                        # a falha nao pode derrubar o run inteiro.
                        logger.exception(
                            "Could not persist failure for %s; reconnecting",
                            enriched.external_id,
                        )
                        conn = ensure_connection(conn, target)
    finally:
        stats.duration_seconds = round(time.monotonic() - started, 2)
        stats.llm_seconds = round(stats.llm_seconds, 2)
        record_run(conn, target, started_at, dry_run, stats)
        logger.info("Run finished", extra={"event": "run_summary", **asdict(stats)})
    return stats


def record_run(
    conn: psycopg2.extensions.connection,
    dsn: str,
    started_at: datetime,
    dry_run: bool,
    stats: RunStats,
) -> None:
    """Guarda a rodada para a tela de status; falhar aqui nao derruba o resultado."""
    try:
        conn = ensure_connection(conn, dsn)
        save_run(conn, started_at, dry_run, asdict(stats))
    except psycopg2.Error:
        logger.exception("Could not record the run history")
    finally:
        conn.close()


def publisher_configured(publisher: TelegramPublisher) -> bool:
    return bool(getattr(publisher, "configured", True))


def queue_delivery(
    conn: psycopg2.extensions.connection,
    publisher: TelegramPublisher,
    external_id: str,
    stats: RunStats,
) -> int:
    """Item aprovado que nao chegou ao Telegram vai para a fila, em vez de sumir."""
    attempted = publisher_configured(publisher)
    reason = str(getattr(publisher, "last_error", "") or "Falha ao publicar")
    attempts = mark_pending_delivery(conn, external_id, reason, attempted)
    stats.delivery_pending += 1
    if attempted:
        stats.delivery_failed += 1
    return attempts


def candidate_from_row(row: dict) -> ReleaseCandidate:
    return ReleaseCandidate(
        external_id=row["external_id"],
        title=row["title"],
        url=row["url"],
        channel=row["channel"],
        category=row["category"],
        duration=int(row.get("duration") or 0),
        upload_date=row.get("upload_date"),
        thumbnail=row.get("thumbnail"),
        description=row.get("description") or "",
        source=row.get("source") or YOUTUBE_SOURCE,
    )


async def deliver_pending(
    conn: psycopg2.extensions.connection,
    publisher: TelegramPublisher,
    stats: RunStats,
    limit: int = DELIVERY_BATCH,
) -> None:
    """Reenvia a fila de entrega antes de buscar novidades.

    Sem Telegram configurado nao ha o que tentar; os itens esperam na fila. Um item
    cuja estreia ja chegou sai da fila: anunciar algo que ja estreou fere o release gate.
    """
    if not publisher_configured(publisher):
        return
    for row in pending_deliveries(conn, limit):
        candidate = candidate_from_row(row)
        if not claim_delivery(conn, candidate.external_id):
            continue
        stored = row["analysis"] if isinstance(row["analysis"], dict) else {}
        analysis = analysis_from_json(candidate, stored)
        if not confirmed_upcoming(analysis):
            mark_skipped(conn, candidate.external_id, "Estreia chegou antes da entrega")
            stats.delivery_expired += 1
            continue
        if await publisher.publish(candidate, analysis):
            mark_posted(conn, candidate.external_id)
            stats.posted += 1
            stats.redelivered += 1
            continue
        reason = str(getattr(publisher, "last_error", "") or "Falha ao publicar")
        attempts = mark_pending_delivery(conn, candidate.external_id, reason, attempted=True)
        stats.delivery_failed += 1
        if attempts >= MAX_DELIVERY_ATTEMPTS:
            mark_failed(
                conn,
                candidate.external_id,
                f"Entrega falhou {attempts} vezes: {reason}",
            )


def skip(
    conn: psycopg2.extensions.connection, dry_run: bool, external_id: str, reason: str
) -> None:
    if not dry_run:
        mark_skipped(conn, external_id, reason)


def discover(settings: Settings, stats: RunStats | None = None) -> list[ReleaseCandidate]:
    on_error = stats.record_source_error if stats else None
    candidates: list[ReleaseCandidate] = list(discover_extra_sources(settings, on_error))
    for category, channel in settings.parsed_sources:
        candidates.extend(
            get_channel_candidates(
                category=category,
                channel=channel,
                limit=settings.source_limit,
                max_duration=max(settings.max_transcription_seconds * 2, 900),
                extra_opts=settings.yt_dlp_opts,
                on_error=on_error,
            )
        )
    return interleave_by_source(candidates)


def interleave_by_source(candidates: list[ReleaseCandidate]) -> list[ReleaseCandidate]:
    """Alterna as fontes preservando recencia dentro de cada uma.

    Sem isso, feeds e lojas (datados do dia da coleta) ocupariam todo o
    max_items_per_run e os trailers do YouTube nunca seriam analisados.
    """
    grouped: dict[str, list[ReleaseCandidate]] = {}
    for candidate in candidates:
        grouped.setdefault(candidate.source, []).append(candidate)
    for items in grouped.values():
        items.sort(key=lambda item: item.upload_date or "", reverse=True)
    order = sorted(grouped, key=lambda name: (name != YOUTUBE_SOURCE, name))
    ordered: list[ReleaseCandidate] = []
    for index in range(max((len(items) for items in grouped.values()), default=0)):
        for name in order:
            items = grouped[name]
            if index < len(items):
                ordered.append(items[index])
    return ordered


def maybe_transcribe(
    settings: Settings,
    candidate: ReleaseCandidate,
    breaker: CircuitBreaker | None = None,
    stats: RunStats | None = None,
) -> str:
    if not settings.analyze_video_content:
        return ""
    # Fontes sem video proprio (Steam, Kitsu, RSS) seguem so com metadados.
    if candidate.source != YOUTUBE_SOURCE:
        return ""
    if candidate.duration > settings.max_transcription_seconds:
        return ""
    if breaker and breaker.is_open:
        return ""
    audio_path: Path | None = None
    try:
        audio_path = Path(download_audio(candidate, settings.audio_dir, settings.yt_dlp_opts))
        transcript = transcribe_audio(
            audio_path, settings.whisper_base_url, settings.whisper_timeout
        )
    except Exception:
        if breaker:
            breaker.record_failure()
        if stats:
            stats.transcription_failed += 1
        logger.exception(
            "Transcription failed for %s; continuing with metadata only",
            candidate.external_id,
        )
        return ""
    finally:
        if audio_path is not None:
            audio_path.unlink(missing_ok=True)
    if breaker:
        breaker.record_success()
    if stats:
        stats.transcribed += 1
    return transcript


def retry_deliveries_sync(settings: Settings, dsn: str | None = None) -> RunStats:
    """Reenvio pedido pelo painel, fora de uma rodada."""
    target = dsn or settings.postgres_dsn
    conn = get_connection(target)
    try:
        try:
            settings = effective_settings(settings, read_overrides(conn))
        except Exception:
            logger.exception("Failed to load settings overrides; using environment values")
            conn.rollback()
        publisher = TelegramPublisher(settings.telegram_bot_token, settings.telegram_chat_id)
        stats = RunStats()
        if not publisher.configured:
            raise TelegramNotConfiguredError
        asyncio.run(deliver_pending(conn, publisher, stats))
        return stats
    finally:
        conn.close()


class TelegramNotConfiguredError(RuntimeError):
    """Sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID nao ha para onde reenviar."""


def run_sync(
    settings: Settings,
    limit: int | None = None,
    dry_run: bool = False,
    dsn: str | None = None,
) -> RunStats:
    return asyncio.run(run_pipeline(settings=settings, limit=limit, dry_run=dry_run, dsn=dsn))
