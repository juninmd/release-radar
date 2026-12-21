from __future__ import annotations

import contextlib
import gzip
import hashlib
import hmac
import json
import logging
import math
import threading
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from psycopg2.extras import RealDictCursor

from .analyzer import analysis_from_json
from .config import Settings, get_settings
from .db import get_connection, pending_deliveries, recent_runs
from .dedupe import row_work_keys
from .hype import hype_score
from .ics import build_calendar
from .jobs import RunJob
from .links import link_kind
from .models import ReleaseCandidate
from .pipeline import TelegramNotConfiguredError, retry_deliveries_sync
from .release_policy import release_state
from .settings_store import (
    coerce,
    effective_settings,
    public_settings,
    read_overrides,
    write_overrides,
)
from .web_support import Database, RateLimiter, TTLCache
from .work_identity import classify_video_title

STATIC = Path(__file__).with_name("static")
FILES = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}
MAX_BODY_BYTES = 64 * 1024
# Corpos menores que isto nao compensam o gzip (cabecalhos + CPU).
GZIP_MIN_BYTES = 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
ROUTES: dict[str, set[str]] = {
    "/api/health": {"GET"},
    "/healthz": {"GET"},
    "/api/releases": {"GET"},
    "/api/run": {"GET", "POST"},
    "/api/settings": {"GET", "PUT"},
    "/api/runs": {"GET"},
    "/api/deliveries": {"GET"},
    "/api/deliveries/retry": {"POST"},
    "/api/calendar.ics": {"GET"},
}
# Rotas de gerencia: exigem token (ou escrita anonima local) e Host confiavel.
PRIVATE_ROUTES = {"/api/settings", "/api/run", "/api/runs", "/api/deliveries"}
CATEGORIES = {"movies", "series", "games", "anime"}
# Quantas rodadas a tela de status usa para o historico por fonte.
STATUS_WINDOW = 10
logger = logging.getLogger(__name__)
# Ocultar clipes e repetidos exige ler alem de `limit`; le em lotes ate completar a lista.
BATCH_SIZE = 240
MAX_SCANNED_ROWS = 5000
TRAILER_TYPES = {"trailer", "teaser", "announcement"}


class PanelServer(ThreadingHTTPServer):
    """Servidor do painel com fila de conexoes maior que o padrao (5) do socketserver.

    Com fila 5, rajadas de clientes (o app desktop e varias abas) perdiam SYN e esperavam
    o reenvio do TCP (1 s, 3 s...): p99 de varios segundos com o servidor ocioso.
    """

    request_queue_size = 128
    daemon_threads = True


def accepts_gzip(header: str) -> bool:
    """Negocia gzip pelo RFC 9110: q=0 explicito vence o curinga `*`."""
    explicit: float | None = None
    wildcard: float | None = None
    for part in header.split(","):
        name, _, params = part.strip().partition(";")
        name = name.strip().lower()
        if name not in {"gzip", "*"}:
            continue
        quality = 1.0
        for param in params.split(";"):
            key, _, value = param.strip().partition("=")
            if key.strip().lower() == "q":
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
                break
        if name == "gzip":
            explicit = quality if explicit is None else max(explicit, quality)
        else:
            wildcard = quality if wildcard is None else max(wildcard, quality)
    accepted = explicit if explicit is not None else wildcard
    return accepted is not None and accepted > 0


class EncodedBody:
    """Corpo pronto (bytes + gzip + ETag), calculado uma vez e reaproveitado."""

    __slots__ = ("raw", "gz", "etag", "gz_etag")

    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        self.gz = gzip.compress(raw, compresslevel=6) if len(raw) >= GZIP_MIN_BYTES else None
        self.etag = hashlib.sha256(raw).hexdigest()[:16]
        # ETag forte identifica a representacao: gzip e cru tem bytes diferentes.
        self.gz_etag = (
            hashlib.sha256(self.gz).hexdigest()[:16] if self.gz is not None else self.etag
        )

    def etag_for(self, gzipped: bool) -> str:
        value = self.gz_etag if gzipped and self.gz is not None else self.etag
        return f'"{value}"'


class StaticFiles:
    """Le e comprime cada arquivo do painel uma vez; relê so quando o arquivo muda no disco."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[tuple[int, int], EncodedBody]] = {}

    def get(self, filename: str) -> EncodedBody:
        path = self._root / filename
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        with self._lock:
            cached = self._entries.get(filename)
            if cached and cached[0] == key:
                return cached[1]
        encoded = EncodedBody(path.read_bytes())
        with self._lock:
            self._entries[filename] = (key, encoded)
        return encoded


class ApiError(Exception):
    """Erro de aplicacao com status HTTP; a mensagem e segura para o cliente."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def list_releases(dsn: str | Database, limit: int = 120) -> list[dict]:
    db = dsn if isinstance(dsn, Database) else Database(dsn, maxconn=1)
    try:
        items: list[dict] = []
        seen_works: set[str] = set()
        cursor: tuple[object, int] | None = None
        scanned = 0
        while len(items) < limit and scanned < MAX_SCANNED_ROWS:
            rows = fetch_batch(db, cursor)
            if not rows:
                break
            scanned += len(rows)
            for row in rows:
                if len(items) >= limit:
                    break
                item = to_item(row, seen_works)
                if item:
                    items.append(item)
            last = rows[-1]
            if len(rows) < BATCH_SIZE or last["posted_at"] is None:
                break
            cursor = (last["posted_at"], last["id"])
        return items
    finally:
        if db is not dsn:
            db.close()


def fetch_batch(db: Database, cursor: tuple[object, int] | None) -> list[dict]:
    """Proxima pagina (keyset) das publicacoes, da mais recente para a mais antiga."""
    after = "AND (posted_at, id) < (%s, %s)" if cursor else ""
    with db.connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            f"""SELECT id, external_id, source, title, url, channel, category, thumbnail,
                       analysis, analysis_summary, posted_at, work_key, work_keys
                FROM release_items WHERE status = 'posted' AND posted_at IS NOT NULL {after}
                ORDER BY posted_at DESC, id DESC LIMIT %s""",
            (*(cursor or ()), BATCH_SIZE),
        )
        return cur.fetchall()


def hype_fields(row: dict, analysis: dict) -> dict[str, Any]:
    """O mesmo Hype Score do Telegram, recalculado na leitura (a proximidade muda a nota)."""
    candidate = ReleaseCandidate(
        external_id=str(row.get("external_id") or ""),
        title=str(row.get("title") or ""),
        url=str(row.get("url") or ""),
        channel=str(row.get("channel") or ""),
        category=str(row.get("category") or ""),
        duration=0,
        upload_date=None,
        thumbnail=None,
        source=str(row.get("source") or "youtube"),
    )
    parsed = analysis_from_json(candidate, analysis)
    signals = parsed.hype
    return {
        "hype": hype_score(parsed),
        "hype_signals": {
            "fanbase": signals.fanbase,
            "buzz": signals.buzz,
            "track_record": signals.track_record,
            "pedigree": signals.pedigree,
        },
        "hype_rationale": signals.rationale,
    }


def to_item(row: dict, seen_works: set[str]) -> dict | None:
    analysis = row["analysis"] if isinstance(row["analysis"], dict) else {}
    kind = link_kind(row["url"], row["source"])
    content_type = video_content_type(kind, row["title"], analysis)
    if content_type == "clip" or not_new_work(row, seen_works):
        return None
    return {
        **hype_fields(row, analysis),
        "id": row["external_id"],
        "source": row["source"],
        "kind": kind,
        "content_type": content_type,
        "title": analysis.get("title") or row["title"],
        "url": row["url"],
        "channel": row["channel"],
        "category": row["category"],
        "thumbnail": row["thumbnail"],
        "summary": analysis.get("synopsis") or row["analysis_summary"] or "",
        "release_window": analysis.get("release_window") or "A definir",
        "release_date": str(analysis.get("release_date") or ""),
        "availability": release_state(
            str(analysis.get("release_date") or ""),
            str(analysis.get("release_status") or "unknown"),
        ),
        "why_it_matters": analysis.get("why_it_matters") or "",
        "platforms": analysis.get("platforms")
        if isinstance(analysis.get("platforms"), list)
        else [],
        "posted_at": posted_at_utc(row["posted_at"]),
    }


def posted_at_utc(posted: object) -> str | None:
    # TIMESTAMP sem fuso guarda o NOW() do servidor (UTC no deploy); sem offset o navegador erraria.
    if isinstance(posted, datetime):
        return (posted if posted.tzinfo else posted.replace(tzinfo=UTC)).isoformat()
    return posted.isoformat() if isinstance(posted, date) else None


def video_content_type(kind: str, title: str, analysis: dict) -> str:
    """Clipes ja publicados antes do filtro tambem saem do painel; so trailers ficam."""
    if kind != "video":
        return kind
    declared = str(analysis.get("content_type") or "")
    if declared in {"clip", "other"} or classify_video_title(title) == "clip":
        return "clip"
    if declared in TRAILER_TYPES:
        return declared
    return "trailer" if classify_video_title(title) == "trailer" else "video"


def not_new_work(row: dict, seen_works: set[str]) -> bool:
    """True quando outra publicacao mais recente da mesma obra ja entrou na lista."""
    keys = row_work_keys(row)
    if not keys:
        return False
    if seen_works.intersection(keys):
        seen_works.update(keys)
        return True
    seen_works.update(keys)
    return False


def run_history(dsn: str, limit: int = 30) -> dict[str, Any]:
    conn = get_connection(dsn)
    try:
        rows = recent_runs(conn, limit)
    finally:
        conn.close()
    runs = [
        {
            "id": row["id"],
            "started_at": posted_at_utc(row["started_at"]),
            "finished_at": posted_at_utc(row["finished_at"]),
            "dry_run": bool(row["dry_run"]),
            "stats": row["stats"] if isinstance(row["stats"], dict) else {},
        }
        for row in rows
    ]
    return {"runs": runs, "sources": source_health(runs)}


def source_health(runs: list[dict]) -> list[dict[str, Any]]:
    """Historico por fonte nas ultimas rodadas reais, da mais antiga para a mais nova."""
    real = [run for run in runs if not run["dry_run"]][:STATUS_WINDOW][::-1]
    names: set[str] = set()
    for run in real:
        names.update(run["stats"].get("candidates_by_source") or {})
        names.update(run["stats"].get("source_errors") or {})
    health = []
    for name in sorted(names):
        history = []
        for run in real:
            errors = int((run["stats"].get("source_errors") or {}).get(name, 0))
            found = int((run["stats"].get("candidates_by_source") or {}).get(name, 0))
            history.append({"finished_at": run["finished_at"], "ok": errors == 0, "found": found})
        streak = 0
        for entry in reversed(history):
            if entry["ok"]:
                break
            streak += 1
        last_error = next((e["finished_at"] for e in reversed(history) if not e["ok"]), None)
        health.append(
            {
                "source": name,
                "history": history,
                "consecutive_failures": streak,
                "last_error_at": last_error,
                "last_found": history[-1]["found"] if history else 0,
            }
        )
    return health


def delivery_queue(dsn: str) -> list[dict[str, Any]]:
    conn = get_connection(dsn)
    try:
        rows = pending_deliveries(conn, limit=100)
    finally:
        conn.close()
    items = []
    for row in rows:
        analysis = row["analysis"] if isinstance(row["analysis"], dict) else {}
        items.append(
            {
                "id": row["external_id"],
                "title": analysis.get("title") or row["title"],
                "url": row["url"],
                "category": row["category"],
                "attempts": row["delivery_attempts"],
                "error": row["delivery_error"],
                "updated_at": posted_at_utc(row["updated_at"]),
            }
        )
    return items


def load_overrides(dsn: str) -> dict[str, Any]:
    conn = get_connection(dsn)
    try:
        return read_overrides(conn)
    finally:
        conn.close()


def _normalize_host(host_raw: str) -> str:
    host_str = host_raw.strip().lower()
    if not host_str:
        return ""
    if host_str.startswith("["):
        close_bracket = host_str.rfind("]")
        hostname = host_str[1:close_bracket] if close_bracket != -1 else host_str.lstrip("[")
    else:
        hostname = host_str.split(":", 1)[0]
    if hostname.startswith("[") and hostname.endswith("]"):
        hostname = hostname[1:-1]
    return hostname.strip()


def _build_trusted_hosts(bind_host: str, allowed_hosts_setting: str) -> set[str]:
    trusted: set[str] = {_normalize_host(h) for h in LOCAL_HOSTS if _normalize_host(h)}
    norm_bind = _normalize_host(bind_host)
    if norm_bind and norm_bind not in {"0.0.0.0", "::", "0:0:0:0:0:0:0:0"}:
        trusted.add(norm_bind)
    if allowed_hosts_setting:
        for item in allowed_hosts_setting.split(","):
            norm_item = _normalize_host(item)
            if norm_item:
                trusted.add(norm_item)
    return trusted


def create_server(
    dsn: str,
    host: str = "127.0.0.1",
    port: int = 8765,
    settings: Settings | None = None,
    token: str = "",
    allow_anonymous_writes: bool = False,
    *,
    cache_ttl: float = 15.0,
    rate_burst: int = 60,
    rate_per_second: float = 2.0,
    socket_timeout: float = 15.0,
    write_rate_burst: int = 10,
    write_rate_per_second: float = 10 / 60.0,
) -> ThreadingHTTPServer:
    base_settings = settings or get_settings()
    job = RunJob()
    db = Database(dsn)
    cache: TTLCache[list[dict]] = TTLCache(ttl=cache_ttl)
    limiter = RateLimiter(burst=rate_burst, per_second=rate_per_second)
    trusted_hosts = _build_trusted_hosts(host, base_settings.release_radar_allowed_hosts)
    write_limiter = RateLimiter(burst=write_rate_burst, per_second=write_rate_per_second)
    static_files = StaticFiles(STATIC)
    # A lista vem do TTLCache; serializar (~100 KB) e comprimir so quando ela muda.
    releases_body: dict[str, tuple[list[dict], EncodedBody]] = {}
    releases_lock = threading.Lock()

    def encoded_releases(items: list[dict]) -> EncodedBody:
        with releases_lock:
            cached = releases_body.get("items")
            if cached and cached[0] is items:
                return cached[1]
            encoded = EncodedBody(json.dumps({"items": items}, ensure_ascii=False).encode())
            releases_body["items"] = (items, encoded)
            return encoded

    class Handler(BaseHTTPRequestHandler):
        server_version = "ReleaseRadar"
        timeout = socket_timeout

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_DELETE(self) -> None:
            self._dispatch("DELETE")

        def do_PATCH(self) -> None:
            self._dispatch("PATCH")

        def do_HEAD(self) -> None:
            self._dispatch("HEAD")

        def do_OPTIONS(self) -> None:
            self._dispatch("OPTIONS")

        def _dispatch(self, method: str) -> None:
            parts = urlsplit(self.path)
            path = parts.path
            self.extra_headers: dict[str, str] = {}
            # HEAD e o GET sem corpo (RFC 9110): monitores de uptime e apps de agenda o usam.
            self.head_only = method == "HEAD"
            if self.head_only:
                method = "GET"
            try:
                if method in {"PUT", "POST"} or path in PRIVATE_ROUTES:
                    self._require_trusted_host()
                if method in {"POST", "PUT"}:
                    wait = write_limiter.acquire(self.client_address[0])
                    if wait:
                        self.extra_headers["Retry-After"] = str(max(1, math.ceil(wait)))
                        raise ApiError(429, "Muitas requisicoes. Tente novamente em instantes.")

                if path in ROUTES:
                    if method not in ROUTES[path]:
                        self._json(405, {"error": "Metodo nao permitido para esta rota."})
                    elif path == "/api/health":
                        self._json(200, {"status": "ok", "service": "release-radar"})
                    elif path == "/healthz":
                        self._ready()
                    elif path == "/api/releases":
                        self._send_encoded(
                            200, "application/json", encoded_releases(self._releases()), "no-store"
                        )
                    elif path == "/api/run":
                        self._require_token()
                        self._start_run() if method == "POST" else self._json(200, job.snapshot())
                    elif path == "/api/calendar.ics":
                        self._calendar(parse_qs(parts.query).get("category", [""])[0])
                    elif path == "/api/runs":
                        self._require_token()
                        self._json(200, run_history(dsn))
                    elif path == "/api/deliveries":
                        self._require_token()
                        self._json(200, {"items": delivery_queue(dsn)})
                    elif path == "/api/deliveries/retry":
                        self._require_token()
                        self._retry_deliveries()
                    else:
                        self._require_token()
                        self._update_settings() if method == "PUT" else self._json(
                            200, public_settings(base_settings, load_overrides(dsn))
                        )
                elif method == "GET" and path in FILES:
                    self._send_file(path)
                elif path.startswith("/api/"):
                    self._json(404, {"error": "Rota nao encontrada."})
                else:
                    self._error(404)
            except ApiError as err:
                self._json(err.status, {"error": err.message})
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._json(400, {"error": "Corpo JSON invalido."})
            except ValueError as err:
                self._json(400, {"error": str(err) or "Corpo invalido."})
            except TimeoutError:
                self.close_connection = True
                with contextlib.suppress(Exception):
                    self._json(408, {"error": "Tempo limite excedido."})
            except Exception:
                logger.exception("Failed to handle %s %s", method, path)
                self._json(500, {"error": "Falha inesperada."})

        def _releases(self) -> list[dict]:
            wait = limiter.acquire(self.client_address[0])
            if wait:
                self.extra_headers["Retry-After"] = str(max(1, math.ceil(wait)))
                raise ApiError(429, "Muitas requisicoes. Tente novamente em instantes.")
            try:
                return cache.get_or_load("releases", lambda: list_releases(db))
            except Exception:
                logger.exception("Failed to load releases")
                raise ApiError(503, "Nao foi possivel carregar os lancamentos.") from None

        def _calendar(self, category: str) -> None:
            if category and category not in CATEGORIES:
                raise ApiError(400, "Categoria invalida.")
            items = self._releases()
            if category:
                items = [item for item in items if item.get("category") == category]
            body = build_calendar(items, today=date.today()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Disposition", 'inline; filename="release-radar.ics"')
            self._finish_headers(body, csp=True)

        def _retry_deliveries(self) -> None:
            self._require_json_content_type()
            if job.snapshot()["running"]:
                raise ApiError(409, "Ha uma rodada em andamento; ela ja reenvia a fila.")
            run_settings = effective_settings(base_settings, load_overrides(dsn))
            try:
                stats = retry_deliveries_sync(run_settings, dsn)
            except TelegramNotConfiguredError:
                raise ApiError(409, "Configure o Telegram para reenviar a fila.") from None
            self._json(
                200,
                {
                    "redelivered": stats.redelivered,
                    "failed": stats.delivery_failed,
                    "expired": stats.delivery_expired,
                    "items": delivery_queue(dsn),
                },
            )

        def _ready(self) -> None:
            try:
                db.ping()
            except Exception:
                logger.exception("Health check failed")
                raise ApiError(503, "Banco indisponivel.") from None
            self._json(200, {"status": "ok"})

        def _has_valid_token(self) -> bool:
            if not token:
                return False
            scheme, _, value = self.headers.get("Authorization", "").partition(" ")
            return scheme.lower() == "bearer" and hmac.compare_digest(
                value.strip().encode(), token.encode()
            )

        def _require_trusted_host(self) -> None:
            # Com RELEASE_RADAR_API_TOKEN definido e valido a checagem pode ser dispensada,
            # pois o token ja autentica a requisicao.
            if self._has_valid_token():
                return

            raw_host = self.headers.get("Host", "")
            req_host = _normalize_host(raw_host)
            if not req_host or req_host not in trusted_hosts:
                raise ApiError(421, "Host nao permitido.")

            raw_origin = self.headers.get("Origin", "")
            if raw_origin:
                origin_hostname = urlsplit(raw_origin).hostname or ""
                origin_host = _normalize_host(origin_hostname)
                if not origin_host or origin_host not in trusted_hosts:
                    raise ApiError(421, "Host nao permitido.")

        def _require_token(self) -> None:
            if token:
                if not self._has_valid_token():
                    raise ApiError(401, "Nao autorizado.")
                return
            if allow_anonymous_writes:
                return
            raise ApiError(
                403,
                "Escrita desabilitada: defina RELEASE_RADAR_API_TOKEN para expor o painel.",
            )

        def _require_json_content_type(self) -> None:
            """Exigir JSON derruba o POST "simples" que uma pagina hostil dispararia.

            Vale mesmo sem corpo: um POST vazio (form/no-cors) nao tem preflight.
            """
            if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
                raise ApiError(415, "Envie Content-Type: application/json.")

        def _read_json(self, optional: bool = False) -> dict[str, Any]:
            if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
                raise ApiError(411, "Transfer-Encoding chunked nao suportado.")
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                if optional:
                    return {}
                raise ApiError(400, "Corpo JSON ausente.")
            try:
                length = int(raw_length)
            except ValueError as err:
                raise ApiError(400, "Content-Length invalido.") from err
            if length < 0:
                raise ApiError(400, "Content-Length invalido.")
            if length == 0:
                if optional:
                    return {}
                raise ApiError(400, "Corpo JSON ausente.")
            if length > MAX_BODY_BYTES:
                raise ApiError(413, "Corpo grande demais.")
            raw = self.rfile.read(length)
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ApiError(400, "Envie um objeto JSON.")
            return data

        def _start_run(self) -> None:
            self._require_json_content_type()
            body = self._read_json(optional=True)
            raw_dry_run = body.get("dry_run", False)
            if not isinstance(raw_dry_run, bool):
                raise ApiError(400, "dry_run deve ser verdadeiro ou falso.")
            dry_run = raw_dry_run
            raw_limit = body.get("limit")
            limit: int | None = None
            if raw_limit is not None:
                try:
                    limit = coerce("max_items_per_run", raw_limit)
                except ValueError as error:
                    raise ApiError(400, f"limit invalido: {error}") from error
            run_settings = effective_settings(base_settings, load_overrides(dsn))
            if not job.start(run_settings, dry_run=dry_run, limit=limit, dsn=dsn):
                payload = {"accepted": False, **job.snapshot()}
                self._json(409, payload)
                return
            self._json(202, {"accepted": True, **job.snapshot()})

        def _update_settings(self) -> None:
            self._require_json_content_type()
            body = self._read_json()
            conn = get_connection(dsn)
            try:
                saved = write_overrides(conn, body)
                overrides = read_overrides(conn)
            finally:
                conn.close()
            payload = public_settings(base_settings, overrides)
            payload["saved"] = sorted(saved)
            self._json(200, payload)

        def _send_file(self, path: str) -> None:
            filename, mime = FILES[path]
            encoded = static_files.get(filename)
            use_gzip = encoded.gz is not None and accepts_gzip(
                self.headers.get("Accept-Encoding", "")
            )
            etag = encoded.etag_for(use_gzip)
            if_none_match = self.headers.get("If-None-Match") or ""
            if etag in [tag.strip() for tag in if_none_match.split(",")]:
                self.send_response(304)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("ETag", etag)
                if encoded.gz is not None:
                    self.send_header("Vary", "Accept-Encoding")
                self._finish_headers(b"", csp=True, send_body=False)
                return
            # Revalida a cada uso: um deploy novo aparece na hora; sem mudanca, vem 304.
            self._send_encoded(200, mime, encoded, "no-cache", etag=True, use_gzip=use_gzip)

        def _send_encoded(
            self,
            status: int,
            mime: str,
            encoded: EncodedBody,
            cache_control: str,
            *,
            etag: bool = False,
            use_gzip: bool | None = None,
        ) -> None:
            if use_gzip is None:
                use_gzip = encoded.gz is not None and accepts_gzip(
                    self.headers.get("Accept-Encoding", "")
                )
            self.send_response(status)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Cache-Control", cache_control)
            if etag:
                self.send_header("ETag", encoded.etag_for(use_gzip))
            if encoded.gz is not None:
                self.send_header("Vary", "Accept-Encoding")
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
            body = encoded.gz if use_gzip and encoded.gz is not None else encoded.raw
            self._finish_headers(body, csp=True)

        def _error(self, status: int) -> None:
            self.send_error(status)

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self._finish_headers(body, csp=True)

        def _finish_headers(self, body: bytes, *, csp: bool, send_body: bool = True) -> None:
            for name, value in self.extra_headers.items():
                self.send_header(name, value)
            self.send_header("X-Content-Type-Options", "nosniff")
            if csp:
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; img-src 'self' https: data:; "
                    "script-src 'self'; style-src 'self'; connect-src 'self'; "
                    "base-uri 'none'; frame-ancestors 'none'",
                )
            if send_body:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if send_body and not getattr(self, "head_only", False):
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            logger.info("%s - %s", self.address_string(), format % args)

    server = PanelServer((host, port), Handler)
    original_close = server.server_close

    def close() -> None:
        original_close()
        db.close()

    server.server_close = close  # type: ignore[method-assign]
    return server


def serve(dsn: str, host: str = "127.0.0.1", port: int = 8765) -> None:
    settings = get_settings()
    token = settings.release_radar_api_token.strip()
    local = host.strip().lower() in LOCAL_HOSTS
    allow_anonymous = local or settings.release_radar_allow_anon
    server = create_server(dsn, host, port, settings, token, allow_anonymous_writes=allow_anonymous)
    print(f"Painel do Release Radar: http://{host}:{server.server_port}")
    print("Use Ctrl+C para encerrar. O painel mostra os links publicados pelo bot.")
    if not token and not local and not allow_anonymous:
        logger.warning(
            "RELEASE_RADAR_API_TOKEN vazio em %s: /api/run e /api/settings respondem 403. "
            "Defina o token ou RELEASE_RADAR_ALLOW_ANON=true para liberar.",
            host,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
