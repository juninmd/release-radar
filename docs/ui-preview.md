# Prévia do Release Radar

Capturas de 24/12/2026, feitas com a interface real no Chromium. Os dados são de demonstração:
títulos, datas e notas foram inventados.

## Telas

![Painel no computador, com filtros e cards](previews/desktop.png)

| Tela | Arquivo | De onde sai |
| --- | --- | --- |
| Painel no computador | [desktop.png](previews/desktop.png) | `tests/test_frontend.py` |
| Painel no celular, 390 px | [mobile.png](previews/mobile.png) | `tests/test_frontend.py` |
| Carregando | [loading.png](previews/loading.png) | `tests/test_frontend.py` |
| Nenhum resultado | [empty.png](previews/empty.png) | `tests/test_frontend.py` |
| Falha ao carregar | [error.png](previews/error.png) | `tests/test_frontend.py` |
| Agenda por mês | [agenda.png](previews/agenda.png) | servidor de demonstração |
| Detalhe do Hype Score | [hype.png](previews/hype.png) | servidor de demonstração, `?minhype=60` |
| Widget de desktop | [widget.png](../desktop/docs/previews/widget.png) | servidor de demonstração + Vite |

## Como refazer

As cinco primeiras saem dos próprios testes de navegador:

```bash
RELEASE_RADAR_SCREENSHOT_DIR=docs/previews uv run --group browser pytest -q tests/test_frontend.py
```

`home.png` e `mobile-home.png`, usadas no README, são o topo de `desktop.png` e `mobile.png`.

As outras usam o servidor de demonstração, com PostgreSQL efêmero:

```bash
uv run --with pgserver python desktop/scripts/local_api.py          # painel em http://127.0.0.1:8765
cd desktop && VITE_API_BASE=http://127.0.0.1:8765 bun run dev       # widget em http://localhost:1420
```

As capas do servidor de demonstração vêm de `picsum.photos`. Sem acesso a esse site o card mostra
o marcador de radar, como nas imagens acima.

## API

Resposta de `GET /api/releases` no banco isolado de testes: [200](previews/api-example.json) e
[503](previews/api-error-example.json). O retorno traz até 120 itens, só com status `posted`, e o
erro 503 não expõe detalhes da conexão.

## CLI

A saída de `--help` está em [terminal.txt](terminal.txt). Uma rodada de teste com todas as fontes
desligadas, sem Telegram nem LLM:

```console
$ release-radar run --dry-run --limit 3
INFO     Discovered 0 candidates
INFO     Run finished
           Resultado da busca · teste a seco
│ Links encontrados                       │          0 │
│ Novos links registrados                 │          0 │
│ Itens analisados                        │          0 │
│ Publicados no Telegram                  │          0 │
│ Já encontrados anteriormente            │          0 │
│ Sem anúncio de estreia                  │          0 │
│ Já lançados                             │          0 │
│ Estreia futura não confirmada           │          0 │
│ Clipes e comentários (não são trailers) │          0 │
│ Trailer de obra já publicada            │          0 │
│ Falhas de processamento                 │          0 │
│ Aguardando entrega (fila)               │          0 │
│ Reenviados da fila                      │          0 │
│ Falhas de entrega no Telegram           │          0 │
│ Saíram da fila (estreia chegou)         │          0 │
```

Os logs vão para `stderr`; com `--json`, `stdout` traz só o objeto JSON.
