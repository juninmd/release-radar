"""Anuncio aprovado que o Telegram recusa entra na fila e e reenviado, nao some."""

from __future__ import annotations

import asyncio

import pytest

from release_radar import pipeline
from release_radar.analyzer import analysis_from_json
from release_radar.config import Settings
from release_radar.db import get_connection, get_item, init_db, recent_runs
from release_radar.models import ReleaseCandidate


def game(item_id: str, title: str) -> ReleaseCandidate:
    return ReleaseCandidate(
        external_id=f"steam:{item_id}",
        title=title,
        url=f"https://store.steampowered.com/app/{item_id}",
        channel="Steam",
        category="games",
        duration=0,
        upload_date="20261201",
        thumbnail=None,
        description="",
        source="steam",
    )


class FlakyPublisher:
    def __init__(self, configured: bool = True) -> None:
        self.configured = configured
        self.fail = True
        self.last_error = ""
        self.published: list[str] = []

    async def publish(self, candidate, _analysis) -> bool:
        if not self.configured:
            self.last_error = "Telegram não configurado"
            return False
        if self.fail:
            self.last_error = "RetryAfter: 429"
            return False
        self.published.append(candidate.title)
        return True


@pytest.fixture
def radar(postgres_dsn: str, monkeypatch):
    init_db(postgres_dsn)
    publisher = FlakyPublisher()
    monkeypatch.setattr(pipeline, "TelegramPublisher", lambda *_a: publisher)
    monkeypatch.setattr(pipeline, "maybe_transcribe", lambda *_a: "")
    release = {"date": "2099-05-01"}

    def analyze(candidate, **_kwargs):
        data = {
            "is_release_signal": True,
            "release_status": "upcoming",
            "release_date": release["date"],
            "title": candidate.title,
        }
        return analysis_from_json(candidate, data)

    monkeypatch.setattr(pipeline, "analyze_release", analyze)
    monkeypatch.setattr(Settings, "postgres_dsn", property(lambda _self: postgres_dsn))

    def run(*candidates: ReleaseCandidate, dry_run: bool = False):
        monkeypatch.setattr(pipeline, "discover", lambda *_a: list(candidates))
        return asyncio.run(pipeline.run_pipeline(Settings(_env_file=None), dry_run=dry_run))

    def item(external_id: str) -> dict:
        conn = get_connection(postgres_dsn)
        try:
            row = get_item(conn, external_id)
            assert row is not None
            return row
        finally:
            conn.close()

    return run, publisher, item, release, postgres_dsn


def test_refused_announcement_is_queued_and_delivered_next_round(radar) -> None:
    run, publisher, item, _release, _dsn = radar
    first = run(game("1", "A Última Cidade"))
    assert first.posted == 0
    assert first.delivery_pending == 1
    assert first.delivery_failed == 1
    queued = item("steam:1")
    assert queued["status"] == "pending_delivery"
    assert queued["delivery_attempts"] == 1
    assert "429" in queued["delivery_error"]

    publisher.fail = False
    second = run()
    assert second.redelivered == 1
    assert second.posted == 1
    assert publisher.published == ["A Última Cidade"]
    assert item("steam:1")["status"] == "posted"


def test_without_telegram_items_wait_without_counting_as_failure(radar) -> None:
    run, publisher, item, _release, _dsn = radar
    publisher.configured = False
    stats = run(game("2", "Maré Alta"))
    assert stats.delivery_pending == 1
    assert stats.delivery_failed == 0
    assert item("steam:2")["delivery_attempts"] == 0
    # Segue na fila: sem Telegram nao ha tentativa.
    run()
    assert item("steam:2")["status"] == "pending_delivery"


def test_queue_gives_up_after_max_attempts(radar) -> None:
    run, _publisher, item, _release, _dsn = radar
    run(game("3", "Lâmina de Vidro"))
    for _ in range(pipeline.MAX_DELIVERY_ATTEMPTS - 1):
        run()
    row = item("steam:3")
    assert row["status"] == "failed"
    assert row["delivery_attempts"] == pipeline.MAX_DELIVERY_ATTEMPTS


def test_premiere_that_arrived_before_delivery_leaves_the_queue(radar) -> None:
    run, publisher, item, release, dsn = radar
    run(game("4", "Ecos do Deserto"))
    conn = get_connection(dsn)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE release_items SET analysis = jsonb_set(analysis, '{release_date}', "
            "'\"2020-01-01\"') WHERE external_id = 'steam:4'"
        )
    conn.commit()
    conn.close()
    publisher.fail = False
    stats = run()
    assert stats.delivery_expired == 1
    assert publisher.published == []
    assert item("steam:4")["status"] == "skipped"


def test_each_round_is_recorded_for_the_status_screen(radar) -> None:
    run, _publisher, _item, _release, dsn = radar
    run(game("5", "Fronteira de Órion"))
    run(dry_run=True)
    conn = get_connection(dsn)
    try:
        runs = recent_runs(conn)
    finally:
        conn.close()
    assert [entry["dry_run"] for entry in runs] == [True, False]
    assert runs[1]["stats"]["delivery_pending"] == 1
    assert runs[1]["stats"]["candidates_by_source"] == {"steam": 1}
