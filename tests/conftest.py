from __future__ import annotations

import ipaddress
import os
import socket
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg2
import pytest
from psycopg2 import sql
from psycopg2.extensions import make_dsn

PUBLIC_TEST_IP = "93.184.216.34"


@pytest.fixture(autouse=True)
def offline_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testes nao resolvem DNS de verdade; nomes ficticios viram um IP publico de exemplo.

    A barreira de SSRF bloqueia quando o DNS falha, entao sem isto qualquer teste com
    host ficticio (example.test) seria recusado. IPs literais e localhost seguem reais,
    porque os testes da API conectam no servidor local. Testes de net_guard sobrescrevem.
    """
    real_getaddrinfo = socket.getaddrinfo

    def fake_getaddrinfo(host: object, *args: object, **kwargs: object) -> list:
        name = str(host or "").strip("[]").lower()
        if name in {"localhost", ""} or _is_ip(name):
            return real_getaddrinfo(host, *args, **kwargs)  # type: ignore[arg-type]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_TEST_IP, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


@pytest.fixture(autouse=True)
def no_real_youtube(monkeypatch: pytest.MonkeyPatch) -> None:
    """yt-dlp fala com o YouTube por conta propria (sem httpx nem o DNS falso acima).

    Um teste que dispare uma rodada com os canais padrao falha aqui, em vez de baixar
    paginas reais do YouTube em segundo plano. Quem precisa do yt-dlp substitui
    `release_radar.youtube._yt_dlp` com um dublê.
    """

    def blocked() -> object:
        raise RuntimeError("teste tentou usar o yt-dlp de verdade; desligue youtube_sources")

    monkeypatch.setattr("release_radar.youtube._yt_dlp", blocked)


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


@pytest.fixture
def postgres_dsn(tmp_path: Path) -> Iterator[str]:
    """Cada teste usa um schema isolado, nunca as tabelas do banco configurado."""
    dsn = os.environ.get("RELEASE_RADAR_TEST_DSN")
    if not dsn:
        pgserver = pytest.importorskip("pgserver", reason="requer Postgres de teste ou pgserver")
        server = pgserver.get_server(tmp_path / "pg")
        try:
            yield server.get_uri()
        finally:
            server.cleanup()
        return

    schema = f"test_radar_{uuid.uuid4().hex}"
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        yield make_dsn(dsn, options=f"-c search_path={schema}")
    finally:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        conn.close()
