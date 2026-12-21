# Rodada de QA · 21/12/2026

Teste manual de ponta a ponta, como um usuário rodando o projeto na máquina: suíte completa,
painel demo (`desktop/scripts/local_api.py`) no Chromium (desktop e celular), API com `curl`,
CLI sem rede, e o app desktop em modo navegador (`bun run dev` com `VITE_API_BASE`).

## O que foi testado

| Área | Como | Resultado |
|---|---|---|
| Lint, tipos, testes | `ruff`, `mypy`, `pytest` (com testes de navegador), `npm run check`, `bun test` | Passavam, mas a suíte acessava a internet (bug 1) |
| Painel: lista, abas, busca, filtros, ordenação | Playwright em 1280×900 e 390×844 | OK (busca sem acento, por fonte e por categoria) |
| Painel: detalhes e Hype | "Ver detalhes" em cada cartão | Bug 7 |
| Painel: agenda, "+ Calendário", "Assinar agenda" | Download do `.ics` e comparação com o feed | Bug 6 |
| Painel: Status do radar | Depois de uma rodada sem rede | Bug 5 |
| API | `GET`/`HEAD`/`PUT` em todas as rotas, entradas inválidas | Bugs 2, 8 e 10 |
| CLI | `release-radar run --dry-run` sem rede, `release-radar` sem subcomando | Bugs 3 e 4 |
| App desktop | Lista, ajustes, fontes e rodada, 420×760 | Bug 9 |

## Bugs encontrados e corrigidos

1. **A suíte de testes acessava o YouTube, RSS e Steam de verdade.**
   `test_release_radar_allowed_hosts_setting` aceitava uma rodada com as fontes padrão, que
   seguia em segundo plano pelo resto da suíte. Antes: cerca de 250 conexões externas
   (YouTube, Variety, Steam…) por execução. Depois: 0. Os fixtures da API usam fontes
   desligadas e o `conftest.py` bloqueia o yt-dlp real em qualquer teste.
2. **`HEAD` respondia 404/405** em `/`, `/healthz`, `/api/releases` e `/api/calendar.ics`.
   Monitores de uptime e apps de agenda usam `HEAD`. Agora responde como o `GET`, sem corpo.
3. **Rodada sem rede saía com código 0.** Com as 48 fontes falhando, o `run` terminava como
   "sucesso" e o agendador nunca alertava. Agora sai com 1 quando nenhuma fonte trouxe link
   e houve erro de fonte. O `release-radar` sem subcomando também saía com 0; agora 2.
4. **Log com 22.098 linhas** na mesma rodada sem rede: traceback completo de cada canal e o
   yt-dlp imprimindo os próprios erros no stderr. Agora uma linha por fonte (353 linhas, a
   maioria da tabela final); o traceback fica no `--verbose`.
5. **"Status do radar" escondia a falha das fontes**: "0 publicados · 0 analisados", como um
   dia sem novidades. Agora: "· 48 fontes falharam". Print: `qa-status-fontes.png`.
6. **Evento duplicado na agenda.** O "+ Calendário" do cartão e o feed `/api/calendar.ics`
   geravam UIDs diferentes (`steam-demo4@…` e um hash) e títulos diferentes ("Estreia: X" e
   "Jogo: X"). Quem baixava um evento e também assinava a agenda via a estreia duas vezes.
   Agora os dois usam o mesmo UID, título e descrição, e o download quebra linhas em 75
   octetos como o feed (RFC 5545).
7. **"Por que hype" com quatro barras zeradas** quando a análise não traz sinais (sem LLM,
   o heurístico). Agora explica de onde veio a nota. O demo ganhou sinais em quatro itens
   para mostrar os dois casos. Print: `qa-hype-explicado.png`.
8. **Ajustes aceitavam valores que quebram a rodada em silêncio**: canal `movies|not a
   channel`, categoria digitada em português (`filmes|@KinoCheck`, que virava uma quinta
   categoria que o painel não filtra) e `steam_country` `<script>`. Agora respondem 400 com
   a mensagem do campo.
9. **App desktop: botão "Atualizar" escondido atrás do primeiro cartão.** O flex encolhia a
   barra de status. Print: `qa-desktop-atualizar.png`.
10. **Rota `/api/*` inexistente devolvia HTML em inglês**; agora JSON, como o resto da API.

## Evidências da API (depois)

```text
HEAD /                    200   (antes: 404)
HEAD /healthz             200   (antes: 405)
HEAD /api/releases        200   (antes: 405)
HEAD /api/calendar.ics    200   (antes: 405)
GET /api/nao-existe       404 {"error": "Rota nao encontrada."}   (antes: página HTML)
PUT {"youtube_sources":"movies|not a channel"}  400 canal invalido (not a channel); use @handle ou channel/UC...
PUT {"youtube_sources":"filmes|@KinoCheck"}     400 categoria 'filmes' invalida; use movies, series, games ou anime
PUT {"steam_country":"<script>"}                400 steam_country deve ser o codigo do pais com 2 letras (ex.: br, us)
```

## CLI sem rede (antes → depois)

```text
release-radar run --dry-run --limit 3   (48 fontes inacessíveis)
código de saída: 0 → 1
linhas no stderr: 22.098 → 353
```

## Sugestões (não feitas neste PR)

- **App desktop sem ordenação nem Hype:** abre com o item mais recente no topo, mesmo já
  lançado; o painel web abre por "Estreia mais próxima". O Hype segue fora do widget
  (o `api.rs` descarta os campos).
- **"Rodar agora" no demo usa as fontes reais:** o `local_api.py` sobe sem desligar as
  fontes, então o botão do app faz uma rodada de verdade contra o banco efêmero.
- **"Fila de entrega (0) · todo anúncio chegou ao Telegram"** aparece mesmo sem Telegram
  configurado; vale dizer "Telegram não configurado".
- **`--dry-run` grava a rodada no histórico** (marcada como teste), embora a ajuda diga
  "não grava". Ajustar o texto ou não gravar.
- **`Reenviar agora`** não trava durante o envio e acumula mensagens de erro a cada clique.
