// Dados ficticios SO para as capturas estaticas: nao faz parte do app.
// ?estado=carregando | vazio | erro mostra os outros estados.
(function () {
  var items = [
 {
  "id": "yt:orion",
  "source": "youtube",
  "kind": "video",
  "content_type": "trailer",
  "title": "Fronteira de Órion",
  "url": "https://youtu.be/demo-orion",
  "channel": "Cinema em foco",
  "category": "movies",
  "thumbnail": "orion",
  "summary": "Uma missão encontra sinais de vida no limite de um sistema desconhecido e precisa decidir se volta para casa.",
  "release_window": "A definir",
  "release_date": "2027-01-22",
  "availability": "upcoming",
  "why_it_matters": "Ficção científica de um estúdio premiado, com elenco conhecido.",
  "platforms": [
   "Cinema"
  ],
  "posted_at": "2026-12-16T09:10:00+00:00",
  "hype": 87,
  "hype_signals": {
   "fanbase": 9,
   "buzz": 8,
   "track_record": 7,
   "pedigree": 9
  },
  "hype_rationale": "Franquia com base de fãs grande e muito comentada nesta semana."
 },
 {
  "id": "steam:cidade",
  "source": "steam",
  "kind": "catalog",
  "content_type": "catalog",
  "title": "A Última Cidade",
  "url": "https://store.steampowered.com/app/123/demo",
  "channel": "Steam",
  "category": "games",
  "thumbnail": "cidade",
  "summary": "Construa um lar e escolha o destino de uma civilização em um mundo em ruínas.",
  "release_window": "A definir",
  "release_date": "2026-12-19",
  "availability": "upcoming",
  "why_it_matters": "Sequência de um jogo de estratégia muito bem avaliado.",
  "platforms": [
   "PC",
   "Steam Deck"
  ],
  "posted_at": "2026-12-15T18:00:00+00:00",
  "hype": 72,
  "hype_signals": {
   "fanbase": 7,
   "buzz": 6,
   "track_record": 8,
   "pedigree": 7
  },
  "hype_rationale": "Estúdio com bom histórico no gênero."
 },
 {
  "id": "rss:mare",
  "source": "rss",
  "kind": "article",
  "content_type": "article",
  "title": "Maré Alta: uma nova temporada",
  "url": "https://example.com/mare-alta",
  "channel": "Diário de estreias",
  "category": "series",
  "thumbnail": "mare",
  "summary": "A próxima temporada explora os segredos de uma pequena comunidade costeira.",
  "release_window": "A definir",
  "release_date": "2026-11-28",
  "availability": "released",
  "why_it_matters": "",
  "platforms": [
   "Streaming"
  ],
  "posted_at": "2026-12-10T12:00:00+00:00"
 },
 {
  "id": "kitsu:jardim",
  "source": "kitsu",
  "kind": "catalog",
  "content_type": "catalog",
  "title": "Jardim das Estrelas",
  "url": "https://kitsu.io/anime/demo-jardim",
  "channel": "Kitsu",
  "category": "anime",
  "thumbnail": null,
  "summary": "Dois amigos buscam um jardim que só aparece à noite.",
  "release_window": "2027",
  "release_date": "",
  "availability": "unconfirmed",
  "why_it_matters": "",
  "platforms": [],
  "posted_at": "2026-12-08T12:00:00+00:00",
  "hype": 41,
  "hype_signals": {
   "fanbase": 5,
   "buzz": 3,
   "track_record": 4,
   "pedigree": 4
  },
  "hype_rationale": "Pouco comentado por enquanto."
 },
 {
  "id": "yt:farol",
  "source": "youtube",
  "kind": "video",
  "content_type": "teaser",
  "title": "O Farol do Fim do Mundo",
  "url": "https://youtu.be/demo-farol",
  "channel": "Trailers BR",
  "category": "series",
  "thumbnail": "farol",
  "summary": "Uma faroleira recebe mensagens de navios que afundaram há cem anos.",
  "release_window": "A definir",
  "release_date": "2027-02-05",
  "availability": "upcoming",
  "why_it_matters": "Criadores de uma série de suspense premiada.",
  "platforms": [
   "Streaming"
  ],
  "posted_at": "2026-12-16T07:30:00+00:00",
  "hype": 78,
  "hype_signals": {
   "fanbase": 7,
   "buzz": 9,
   "track_record": 8,
   "pedigree": 7
  },
  "hype_rationale": "Teaser viralizou nas redes."
 },
 {
  "id": "rss:neon",
  "source": "rss",
  "kind": "article",
  "content_type": "article",
  "title": "Neon Drift ganha data de lançamento",
  "url": "https://example.com/neon-drift",
  "channel": "Pixel Notícias",
  "category": "games",
  "thumbnail": "neon",
  "summary": "Corrida arcade com cidades geradas a cada partida e modo cooperativo local.",
  "release_window": "A definir",
  "release_date": "2027-03-12",
  "availability": "upcoming",
  "why_it_matters": "Pequeno estúdio independente com jogo anterior muito elogiado.",
  "platforms": [
   "PC",
   "PS5",
   "Switch 2"
  ],
  "posted_at": "2026-12-12T15:00:00+00:00",
  "hype": 64,
  "hype_signals": {
   "fanbase": 5,
   "buzz": 7,
   "track_record": 7,
   "pedigree": 6
  },
  "hype_rationale": "Boa recepção da demo."
 },
 {
  "id": "yt:duna",
  "source": "youtube",
  "kind": "video",
  "content_type": "announcement",
  "title": "Areias de Kepler",
  "url": "https://youtu.be/demo-kepler",
  "channel": "Cinema em foco",
  "category": "movies",
  "thumbnail": "duna",
  "summary": "A colonização de um planeta desértico esbarra em uma tempestade que dura uma geração.",
  "release_window": "A definir",
  "release_date": "2027-01-08",
  "availability": "upcoming",
  "why_it_matters": "Diretor conhecido por épicos visuais.",
  "platforms": [
   "Cinema",
   "IMAX"
  ],
  "posted_at": "2026-12-05T12:00:00+00:00",
  "hype": 69,
  "hype_signals": {
   "fanbase": 6,
   "buzz": 7,
   "track_record": 7,
   "pedigree": 8
  },
  "hype_rationale": "Anúncio oficial com data marcada."
 },
 {
  "id": "tvmaze:gelo",
  "source": "tvmaze",
  "kind": "catalog",
  "content_type": "catalog",
  "title": "Estação Gelo · Temporada 2",
  "url": "https://www.tvmaze.com/shows/demo",
  "channel": "TVmaze",
  "category": "series",
  "thumbnail": "gelo",
  "summary": "A equipe da base polar enfrenta o inverno mais longo já registrado.",
  "release_window": "A definir",
  "release_date": "2027-01-15",
  "availability": "upcoming",
  "why_it_matters": "",
  "platforms": [
   "Streaming"
  ],
  "posted_at": "2026-12-02T12:00:00+00:00"
 },
 {
  "id": "anilist:lumen",
  "source": "anilist",
  "kind": "catalog",
  "content_type": "catalog",
  "title": "Lúmen: a Biblioteca Viva",
  "url": "https://anilist.co/anime/demo",
  "channel": "AniList",
  "category": "anime",
  "thumbnail": null,
  "summary": "Uma aprendiz descobre que os livros da biblioteca escolhem seus leitores.",
  "release_window": "A definir",
  "release_date": "2027-04-03",
  "availability": "upcoming",
  "why_it_matters": "Adaptação de um mangá popular.",
  "platforms": [
   "Crunchyroll"
  ],
  "posted_at": "2026-12-01T12:00:00+00:00",
  "hype": 58,
  "hype_signals": {
   "fanbase": 7,
   "buzz": 5,
   "track_record": 5,
   "pedigree": 6
  },
  "hype_rationale": "Mangá com público fiel."
 }
];
  var estado = new URLSearchParams(location.search).get("estado");
  for (var i = 0; i < items.length; i++) {
    if (items[i].thumbnail) items[i].thumbnail = new URL("thumbs/" + items[i].thumbnail + ".svg", location.href).href;
  }
  var json = function (status, body) {
    return Promise.resolve(new Response(JSON.stringify(body), { status: status, headers: { "Content-Type": "application/json" } }));
  };
  var runs = { runs: [{ finished_at: "2026-12-16T09:00:00+00:00", dry_run: false, stats: { posted: 3, analyzed: 11, failed: 1 } }],
    sources: [
      { source: "youtube", history: [1,1,1,1,1,1,1,1].map(function (v) { return { finished_at: null, ok: true, found: 6 }; }), consecutive_failures: 0, last_found: 6 },
      { source: "rss", history: [1,1,1,0,1,1,1,1].map(function (v) { return { finished_at: null, ok: !!v, found: v ? 4 : 0 }; }), consecutive_failures: 0, last_found: 4 },
      { source: "steam", history: [1,1,1,1,1,1,0,0].map(function (v) { return { finished_at: null, ok: !!v, found: v ? 2 : 0 }; }), consecutive_failures: 2, last_found: 0 }
    ] };
  var deliveries = { items: [{ id: "x", title: "Neon Drift ganha data de lançamento", attempts: 2, error: "Telegram respondeu 429" }] };
  window.fetch = function (input) {
    var path = new URL(String(input), location.href).pathname;
    if (/\/api\/releases$/.test(path)) {
      if (estado === "carregando") return new Promise(function () {});
      if (estado === "erro") return json(503, { error: "Nao foi possivel carregar os lancamentos." });
      return json(200, { items: estado === "vazio" ? [] : items });
    }
    if (/\/api\/runs$/.test(path)) return json(200, runs);
    if (/\/api\/deliveries$/.test(path)) return json(200, deliveries);
    return json(404, { error: "nao encontrado" });
  };
})();
