"""Agenda das estreias em iCalendar (RFC 5545), para assinar no celular ou no desktop."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

PRODID = "-//Release Radar//Agenda de estreias//PT-BR"
CATEGORY_LABELS = {"movies": "Filme", "series": "Série", "games": "Jogo", "anime": "Anime"}
MAX_LINE_OCTETS = 75


def escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold(line: str) -> str:
    """Quebra em linhas de ate 75 octetos sem cortar um caractere UTF-8 ao meio."""
    out: list[str] = []
    current = ""
    for char in line:
        limit = MAX_LINE_OCTETS if not out else MAX_LINE_OCTETS - 1
        if len((current + char).encode()) > limit:
            out.append(current)
            current = char
        else:
            current += char
    out.append(current)
    return "\r\n ".join(out)


def calendar_uid(item: dict) -> str:
    """O mesmo UID do "+ Calendario" do painel: baixar o evento e assinar nao duplica."""
    raw = str(item.get("id") or item.get("url") or "")
    return f"{re.sub(r'[^A-Za-z0-9._-]', '-', raw)}@release-radar"


def premiere_day(item: dict, today: date) -> date | None:
    """So estreias futuras com dia exato; janela vaga ("2027") nao vira evento."""
    if item.get("availability") != "upcoming":
        return None
    try:
        day = date.fromisoformat(str(item.get("release_date") or ""))
    except ValueError:
        return None
    return day if day > today else None


def build_calendar(
    items: Iterable[dict], today: date | None = None, now: datetime | None = None
) -> str:
    today = today or date.today()
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Release Radar · estreias",
        "X-PUBLISHED-TTL:PT6H",
    ]
    for item in items:
        day = premiere_day(item, today)
        if day is None:
            continue
        uid = calendar_uid(item)
        label = CATEGORY_LABELS.get(str(item.get("category")), "Estreia")
        title = str(item.get("title") or "Estreia")
        description = "\n\n".join(
            part
            for part in (str(item.get("summary") or ""), str(item.get("why_it_matters") or ""))
            if part
        )
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape_text(f'{label}: {title}')}",
            "TRANSP:TRANSPARENT",
        ]
        if description:
            lines.append(f"DESCRIPTION:{escape_text(description)}")
        url = str(item.get("url") or "")
        if url.startswith(("https://", "http://")):
            lines.append(f"URL:{escape_text(url)}")
        lines += [
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{escape_text(f'Amanhã estreia {title}')}",
            "TRIGGER:-P1D",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)
