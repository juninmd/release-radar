from __future__ import annotations

import asyncio
import html
import re
from unittest.mock import AsyncMock

import pytest
from telegram.error import BadRequest, NetworkError

from release_radar.models import HypeSignals, ReleaseAnalysis, ReleaseCandidate
from release_radar.telegram_bot import TelegramPublisher, format_caption, format_message


def test_format_message_contains_analysis_blocks() -> None:
    candidate = ReleaseCandidate(
        external_id="abc",
        title="Trailer X",
        url="https://youtu.be/abc",
        channel="Canal",
        category="games",
        duration=90,
        upload_date=None,
        thumbnail=None,
    )
    analysis = ReleaseAnalysis(
        is_release_signal=True,
        category="games",
        title="Jogo X",
        original_title="Game X",
        release_window="2026",
        platforms=["PC"],
        genres=["RPG"],
        synopsis="Sinopse",
        trailer_reading="Leitura",
        transcript_summary="Resumo",
        why_it_matters="Importa",
        audience="Fans",
        confidence=0.9,
        tags=["rpg"],
        hype=HypeSignals(fanbase=8, rationale="Franquia com base fiel"),
    )

    text = format_message(candidate, analysis)

    assert "Sinopse" in text
    assert "Leitura do trailer" in text
    assert "Resumo transcrito" in text
    assert "PC" in text
    assert "Franquia com base fiel" in text


def test_article_message_has_article_link_without_video_sections() -> None:
    candidate = ReleaseCandidate(
        external_id="rss:1",
        title="Noticia",
        url="https://example.test/post?a=&quot;",
        channel="Revista",
        category="movies",
        duration=0,
        upload_date=None,
        thumbnail=None,
        source="rss",
    )
    analysis = ReleaseAnalysis(
        is_release_signal=True,
        category="movies",
        title="Filme",
        original_title="Filme",
        release_window="2027",
        platforms=[],
        genres=[],
        synopsis="Sinopse",
        trailer_reading="",
        transcript_summary="",
        why_it_matters="Importa",
        audience="Publico",
        confidence=0.8,
    )
    text = format_message(candidate, analysis)
    assert "Abrir artigo" in text
    assert "Leitura do trailer" not in text
    assert "Resumo transcrito" not in text


def test_caption_clips_fields_before_escaping_instead_of_cutting_html() -> None:
    candidate = ReleaseCandidate(
        external_id="abc",
        title="Trailer X",
        url="https://youtu.be/abc",
        channel="Canal & <b>parceiro</b>" * 20,
        category="movies",
        duration=90,
        upload_date=None,
        thumbnail="https://example.test/capa.jpg",
    )
    analysis = ReleaseAnalysis(
        is_release_signal=True,
        category="movies",
        title="A <b>extremamente</b> longa " * 100,
        original_title="Longa",
        release_window="Fevereiro de 2027 & depois" * 10,
        platforms=[],
        genres=[],
        synopsis="Sinopse",
        trailer_reading="",
        transcript_summary="",
        why_it_matters="Importa",
        audience="Fans",
        confidence=0.9,
    )

    caption = format_caption(candidate, analysis)

    assert caption.count("<b>") == caption.count("</b>")
    assert caption.count("<a ") == caption.count("</a>")
    assert caption.endswith("</a>")
    assert "&amp;" in caption and "&lt;" in caption
    assert "…" in caption
    visible = re.sub(r"<[^>]+>", "", html.unescape(caption))
    assert len(visible) <= 1024
    # O texto cortado nao pode deixar entidade/tag pela metade.
    assert not re.search(r"&[a-z]+$|</?[a-z]+[^>]*$", caption)


def test_video_message_names_what_kind_of_video_it_is() -> None:
    candidate = ReleaseCandidate(
        external_id="abc",
        title="Dune | Official Trailer",
        url="https://youtu.be/abc",
        channel="Canal",
        category="movies",
        duration=90,
        upload_date=None,
        thumbnail=None,
    )
    analysis = ReleaseAnalysis(
        is_release_signal=True,
        category="movies",
        title="Duna",
        original_title="Dune",
        release_window="2027",
        platforms=[],
        genres=[],
        synopsis="Sinopse",
        trailer_reading="Leitura",
        transcript_summary="Resumo",
        why_it_matters="Importa",
        audience="Fans",
        confidence=0.9,
        content_type="teaser",
    )

    assert "Tipo: Teaser" in format_message(candidate, analysis)
    assert "Tipo: Teaser" in format_caption(candidate, analysis)
    unknown = ReleaseAnalysis(**{**analysis.__dict__, "content_type": "unknown"})
    assert "Tipo:" not in format_message(candidate, unknown)


def _publisher(photo_error: Exception | None) -> tuple[TelegramPublisher, AsyncMock]:
    bot = AsyncMock()
    bot.send_photo.side_effect = photo_error
    publisher = TelegramPublisher("123:token", "42")
    publisher._bot = bot
    return publisher, bot


def _publish(publisher: TelegramPublisher) -> bool:
    candidate = ReleaseCandidate(
        external_id="rss:1",
        title="Filme",
        url="https://example.test/post",
        channel="Revista",
        category="movies",
        duration=0,
        upload_date=None,
        thumbnail="https://example.test/capa.webp",
        source="rss",
    )
    analysis = ReleaseAnalysis(
        is_release_signal=True,
        category="movies",
        title="Filme",
        original_title="Filme",
        release_window="2027",
        platforms=[],
        genres=[],
        synopsis="Sinopse",
        trailer_reading="",
        transcript_summary="",
        why_it_matters="Importa",
        audience="Publico",
        confidence=0.8,
    )
    return asyncio.run(publisher.publish(candidate, analysis))


def test_rejected_cover_still_publishes_the_announcement() -> None:
    publisher, bot = _publisher(BadRequest("Wrong type of the web page content"))

    assert _publish(publisher) is True
    assert publisher.last_error == ""
    bot.send_message.assert_awaited_once()
    # Sem a foto, a previa do link precisa aparecer.
    assert bot.send_message.await_args.kwargs["disable_web_page_preview"] is False


def test_accepted_cover_keeps_photo_and_text_without_preview() -> None:
    publisher, bot = _publisher(None)

    assert _publish(publisher) is True
    bot.send_photo.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["disable_web_page_preview"] is True


@pytest.mark.parametrize("error", [NetworkError("offline"), RuntimeError("boom")])
def test_other_cover_errors_still_go_to_the_delivery_queue(error: Exception) -> None:
    publisher, bot = _publisher(error)

    assert _publish(publisher) is False
    assert str(error) in publisher.last_error
    bot.send_message.assert_not_awaited()
