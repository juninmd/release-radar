from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .models import ReleaseCandidate

if TYPE_CHECKING:
    from types import ModuleType

logger = logging.getLogger(__name__)


class _YtDlpLogger:
    """Mensagens do yt-dlp vao para o log em DEBUG.

    Sem isto o yt-dlp imprime cada erro direto no stderr, alem do nosso log: sem rede, uma
    rodada com 30 canais despejava milhares de linhas. O erro relevante ja e registrado
    (uma linha) por quem chamou.
    """

    def debug(self, msg: str) -> None:
        logger.debug("yt-dlp: %s", msg)

    def info(self, msg: str) -> None:
        logger.debug("yt-dlp: %s", msg)

    def warning(self, msg: str) -> None:
        logger.debug("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        logger.debug("yt-dlp: %s", msg)


YT_DLP_LOGGER = _YtDlpLogger()


def _log_failure(message: str, target: str, exc: Exception) -> None:
    """Uma linha por falha; o traceback completo so com --verbose (DEBUG)."""
    logger.warning("%s %s: %s", message, target, _short_error(exc))
    logger.debug("%s %s", message, target, exc_info=exc)


def _short_error(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    # O yt-dlp prefixa "ERROR: [youtube:tab] @canal/videos:" e sufixa um pedido de bug report.
    text = text.removeprefix("ERROR: ").split("; please report this issue", 1)[0]
    return text[:240] or type(exc).__name__


def get_channel_candidates(
    category: str,
    channel: str,
    limit: int,
    max_duration: int,
    extra_opts: dict[str, Any] | None = None,
    on_error: Callable[[str, Exception], None] | None = None,
) -> list[ReleaseCandidate]:
    url = f"https://www.youtube.com/{channel}/videos"
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "flat_playlist": True,
        "extract_flat": True,
        "playlistend": limit * 3,
        "logger": YT_DLP_LOGGER,
        **(extra_opts or {}),
    }
    try:
        with _yt_dlp().YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        _log_failure("Failed to fetch channel", channel, exc)
        if on_error:
            on_error(channel, exc)
        return []

    entries = info.get("entries", []) if info else []
    candidates: list[ReleaseCandidate] = []
    for entry in entries:
        if not entry:
            continue
        duration = int(entry.get("duration") or 0)
        # extract_flat frequentemente omite duration (vem 0/None) na aba /videos.
        # So descarta por duracao quando ela e conhecida; duracao real e checada
        # depois em enrich_candidate/maybe_transcribe.
        if duration > max_duration:
            continue
        if entry.get("live_status") == "is_upcoming":
            continue
        video_id = str(entry.get("id") or "")
        if not video_id:
            continue
        candidates.append(
            ReleaseCandidate(
                external_id=video_id,
                title=str(entry.get("title") or ""),
                url=f"https://www.youtube.com/watch?v={video_id}",
                channel=str(entry.get("channel") or channel.lstrip("@")),
                category=category,
                duration=duration,
                upload_date=entry.get("upload_date"),
                thumbnail=entry.get("thumbnail")
                or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            )
        )
    candidates.sort(key=lambda item: item.upload_date or "", reverse=True)
    return candidates[:limit]


def enrich_candidate(
    candidate: ReleaseCandidate, extra_opts: dict[str, Any] | None = None
) -> ReleaseCandidate:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "logger": YT_DLP_LOGGER,
        **(extra_opts or {}),
    }
    try:
        with _yt_dlp().YoutubeDL(opts) as ydl:
            info = ydl.extract_info(candidate.url, download=False)
    except Exception as exc:
        _log_failure("Failed to enrich video", candidate.external_id, exc)
        return candidate

    description = str(info.get("description") or "")
    thumbnail = info.get("thumbnail") or candidate.thumbnail
    duration = int(info.get("duration") or candidate.duration)
    return ReleaseCandidate(
        external_id=candidate.external_id,
        title=str(info.get("title") or candidate.title),
        url=candidate.url,
        channel=str(info.get("channel") or candidate.channel),
        category=candidate.category,
        duration=duration,
        upload_date=info.get("upload_date") or candidate.upload_date,
        thumbnail=thumbnail,
        description=description,
    )


def download_audio(
    candidate: ReleaseCandidate, output_dir: Path, extra_opts: dict[str, Any] | None = None
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    opts: dict[str, Any] = {
        "format": "bestaudio",
        "outtmpl": str(output_dir / "%(id)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        "postprocessor_args": {"ffmpeg": ["-ar", "16000", "-ac", "1"]},
        "logger": YT_DLP_LOGGER,
        **(extra_opts or {}),
    }
    with _yt_dlp().YoutubeDL(opts) as ydl:
        info = ydl.extract_info(candidate.url, download=True)
    video_id = str(info.get("id") or candidate.external_id)
    wav_path = output_dir / f"{video_id}.wav"
    if not wav_path.exists():
        raise FileNotFoundError(f"Expected WAV file not found: {wav_path}")
    return wav_path


def _yt_dlp() -> ModuleType:
    # Import tardio: o yt-dlp so e usado na rodada; o painel web nao paga o custo no boot.
    import yt_dlp

    return yt_dlp
