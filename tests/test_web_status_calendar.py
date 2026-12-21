"""Hype na API, agenda .ics, historico de rodadas e fila de entrega."""

from __future__ import annotations

from datetime import date

import httpx
from test_web_api import api  # noqa: F401 - fixture

from release_radar.analyzer import analysis_from_json
from release_radar.db import (
    get_connection,
    mark_pending_delivery,
    mark_posted,
    reserve_candidate,
    save_analysis,
    save_run,
)
from release_radar.ics import build_calendar, fold
from release_radar.models import ReleaseCandidate


def seed(dsn: str, item_id: str, title: str, release_date: str, posted: bool = True) -> None:
    candidate = ReleaseCandidate(
        external_id=f"steam:{item_id}",
        title=title,
        url=f"https://store.steampowered.com/app/{item_id}",
        channel="Steam",
        category="games",
        duration=0,
        upload_date="20261201",
        thumbnail=None,
        source="steam",
    )
    analysis = analysis_from_json(
        candidate,
        {
            "is_release_signal": True,
            "release_status": "upcoming",
            "release_date": release_date,
            "title": title,
            "synopsis": "Construa, defenda; sobreviva.",
            "confidence": 0.9,
            "content_type": "announcement",
            "hype": {"fanbase": 8, "buzz": 9, "track_record": 6, "pedigree": 7, "rationale": "x"},
        },
    )
    conn = get_connection(dsn)
    try:
        reserve_candidate(conn, candidate, f"hash-{item_id}")
        save_analysis(conn, candidate, "", analysis)
        if posted:
            mark_posted(conn, candidate.external_id)
        else:
            mark_pending_delivery(conn, candidate.external_id, "RetryAfter: 429", attempted=True)
    finally:
        conn.close()


def test_releases_carry_the_same_hype_score_as_telegram(api, postgres_dsn) -> None:  # noqa: F811
    base, _headers = api
    seed(postgres_dsn, "1", "A Última Cidade", "2099-01-10")
    item = httpx.get(f"{base}/api/releases").json()["items"][0]
    assert 0 < item["hype"] <= 100
    assert item["hype_signals"] == {"fanbase": 8, "buzz": 9, "track_record": 6, "pedigree": 7}


def test_calendar_lists_only_future_dated_premieres(api, postgres_dsn) -> None:  # noqa: F811
    base, _headers = api
    seed(postgres_dsn, "1", "A Última Cidade", "2099-01-10")
    seed(postgres_dsn, "2", "Já Saiu", "2001-01-01")
    response = httpx.get(f"{base}/api/calendar.ics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    body = response.text
    assert body.count("BEGIN:VEVENT") == 1
    assert "DTSTART;VALUE=DATE:20990110" in body
    assert "SUMMARY:Jogo: A Última Cidade" in body
    assert r"Construa\, defenda\; sobreviva." in body
    assert httpx.get(f"{base}/api/calendar.ics?category=movies").text.count("VEVENT") == 0
    assert httpx.get(f"{base}/api/calendar.ics?category=xyz").status_code == 400


def test_ics_lines_are_folded_at_75_octets() -> None:
    line = "SUMMARY:" + "é" * 80
    for chunk in fold(line).split("\r\n"):
        assert len(chunk.encode()) <= 75
    text = build_calendar(
        [{"id": "a", "title": "T", "availability": "upcoming", "release_date": "2099-01-01"}],
        today=date(2026, 1, 1),
    )
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")


def test_feed_uid_matches_the_panel_download() -> None:
    """frontend/src/app.ts calendarUid(): mesmo evento nos dois caminhos, sem duplicar."""
    text = build_calendar(
        [
            {
                "id": "steam:123/x y",
                "title": "T",
                "availability": "upcoming",
                "release_date": "2099-01-01",
            }
        ],
        today=date(2026, 1, 1),
    )
    assert "UID:steam-123-x-y@release-radar\r\n" in text


def test_head_works_like_get_without_body(api, postgres_dsn) -> None:  # noqa: F811
    base, _headers = api
    seed(postgres_dsn, "1", "A Última Cidade", "2099-01-10")
    for path in ("/", "/healthz", "/api/health", "/api/releases", "/api/calendar.ics"):
        get = httpx.get(f"{base}{path}", headers={"Accept-Encoding": "identity"})
        head = httpx.head(f"{base}{path}", headers={"Accept-Encoding": "identity"})
        assert head.status_code == 200, path
        assert head.content == b"", path
        assert head.headers["content-type"] == get.headers["content-type"], path
        assert head.headers["content-length"] == str(len(get.content)), path


def test_unknown_api_route_answers_json(api) -> None:  # noqa: F811
    base, _headers = api
    response = httpx.get(f"{base}/api/nao-existe")
    assert response.status_code == 404
    assert response.json() == {"error": "Rota nao encontrada."}
    assert httpx.get(f"{base}/nao-existe").status_code == 404


def test_runs_and_deliveries_require_the_token(api, postgres_dsn) -> None:  # noqa: F811
    base, headers = api
    for path in ("/api/runs", "/api/deliveries"):
        assert httpx.get(f"{base}{path}").status_code == 401
        assert httpx.get(f"{base}{path}", headers=headers).status_code == 200
    retry = httpx.post(f"{base}/api/deliveries/retry", json={})
    assert retry.status_code == 401


def test_runs_report_per_source_streaks(api, postgres_dsn) -> None:  # noqa: F811
    base, headers = api
    conn = get_connection(postgres_dsn)
    try:
        from datetime import datetime

        for errors in ({}, {"youtube": 1}, {"youtube": 2}):
            save_run(
                conn,
                datetime(2026, 12, 1),
                False,
                {"candidates_by_source": {"steam": 3, "youtube": 0}, "source_errors": errors},
            )
        save_run(conn, datetime(2026, 12, 1), True, {"source_errors": {"steam": 9}})
    finally:
        conn.close()
    payload = httpx.get(f"{base}/api/runs", headers=headers).json()
    assert len(payload["runs"]) == 4
    sources = {entry["source"]: entry for entry in payload["sources"]}
    assert sources["youtube"]["consecutive_failures"] == 2
    assert [h["ok"] for h in sources["youtube"]["history"]] == [True, False, False]
    assert sources["steam"]["consecutive_failures"] == 0  # o dry-run nao conta


def test_delivery_queue_is_listed_and_retry_needs_telegram(api, postgres_dsn) -> None:  # noqa: F811
    base, headers = api
    seed(postgres_dsn, "3", "Maré Alta", "2099-02-01", posted=False)
    items = httpx.get(f"{base}/api/deliveries", headers=headers).json()["items"]
    assert [(i["title"], i["attempts"], i["error"]) for i in items] == [
        ("Maré Alta", 1, "RetryAfter: 429")
    ]
    retry = httpx.post(f"{base}/api/deliveries/retry", headers=headers, json={})
    assert retry.status_code == 409
    assert "Telegram" in retry.json()["error"]
