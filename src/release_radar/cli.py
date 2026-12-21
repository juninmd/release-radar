from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

import psycopg2
from rich.console import Console
from rich.table import Table

from .config import get_settings
from .db import init_db
from .logging_setup import configure_logging
from .pipeline import RunStats, run_sync

DB_ERROR_MESSAGE = "Não foi possível conectar ao PostgreSQL. Confira POSTGRES_* no .env.\n"
EXIT_CODES_HELP = (
    "códigos de saída do run: 0 sucesso; 1 rodada concluída com falhas ou interrompida; "
    "2 erro de configuração ou banco"
)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="release-radar", epilog=EXIT_CODES_HELP)
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser(
        "run",
        help="Busca, analisa e publica anúncios de estreias futuras",
        epilog=EXIT_CODES_HELP,
    )
    run.add_argument("--limit", type=positive_int, default=None, help="Máximo de itens analisados")
    run.add_argument("--dry-run", action="store_true", help="Testa sem gravar itens ou publicar")
    run.add_argument("--verbose", action="store_true", help="Exibe logs detalhados")
    run.add_argument("--json", action="store_true", help="Exibe o resultado em JSON para automação")
    web = sub.add_parser("web", help="Inicia o painel de links publicados")
    web.add_argument("--host", default="127.0.0.1", help="Endereço de escuta (padrão: local)")
    web.add_argument(
        "--port", type=positive_int, default=8765, help="Porta do painel (padrão: 8765)"
    )
    web.add_argument("--verbose", action="store_true", help="Exibe logs detalhados do painel")
    args = parser.parse_args()

    if args.command == "web":
        from .web import serve

        if args.port > 65535:
            parser.error("a porta deve estar entre 1 e 65535")
        # Sem isto os logs de acesso e os avisos de exposicao nao aparecem.
        configure_logging(verbose=args.verbose, json_logs=get_settings().json_logs)
        dsn = get_settings().postgres_dsn
        try:
            init_db(dsn)
        except psycopg2.Error:
            parser.exit(1, DB_ERROR_MESSAGE)
        serve(dsn, args.host, args.port)
        return

    if args.command != "run":
        # Sem subcomando e uso incorreto: o agendador nao pode tratar como rodada feita.
        parser.print_help(sys.stderr)
        sys.exit(2)

    settings = get_settings()
    configure_logging(verbose=args.verbose, json_logs=settings.json_logs)
    try:
        stats = run_sync(settings, limit=args.limit, dry_run=args.dry_run)
    except psycopg2.Error:
        parser.exit(2, DB_ERROR_MESSAGE)
    if args.json:
        print(json.dumps(asdict(stats), ensure_ascii=False))
    else:
        print_table(stats, args.dry_run)
    code = run_exit_code(stats)
    if code:
        sys.exit(code)


def run_exit_code(stats: RunStats) -> int:
    """1 quando a rodada terminou com falhas ou foi interrompida, para o agendador alertar.

    Todas as fontes falhando (sem rede, DNS ou bloqueio) tambem conta: a rodada "vazia"
    pareceria um dia sem novidades e o agendador nunca alertaria.
    """
    all_sources_failed = stats.discovered == 0 and bool(stats.source_errors)
    return 1 if stats.failed or stats.aborted or stats.delivery_failed or all_sources_failed else 0


def print_table(stats: RunStats, dry_run: bool) -> None:
    table = Table(title="Resultado da busca" + (" · teste a seco" if dry_run else ""))
    table.add_column("Resultado")
    table.add_column("Quantidade", justify="right")
    labels = {
        "discovered": "Links encontrados",
        "reserved": "Novos links registrados",
        "analyzed": "Itens analisados",
        "posted": "Publicados no Telegram",
        "skipped_existing": "Já encontrados anteriormente",
        "skipped_not_release": "Sem anúncio de estreia",
        "skipped_released": "Já lançados",
        "skipped_unconfirmed": "Estreia futura não confirmada",
        "skipped_clip": "Clipes e comentários (não são trailers)",
        "skipped_duplicate": "Trailer de obra já publicada",
        "failed": "Falhas de processamento",
        "delivery_pending": "Aguardando entrega (fila)",
        "redelivered": "Reenviados da fila",
        "delivery_failed": "Falhas de entrega no Telegram",
        "delivery_expired": "Saíram da fila (estreia chegou)",
    }
    for key, label in labels.items():
        table.add_row(label, str(getattr(stats, key)))
    for source, errors in sorted(stats.source_errors.items()):
        table.add_row(f"Falhas na fonte {source}", str(errors))
    table.caption = f"{stats.duration_seconds:.1f}s no total, {stats.llm_seconds:.1f}s na análise"
    if stats.aborted:
        table.caption += f" · rodada interrompida: {stats.aborted}"
    Console().print(table)


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("informe um número inteiro positivo") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("informe um número inteiro maior que zero")
    return parsed
