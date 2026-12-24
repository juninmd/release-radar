import { describe, expect, it, vi } from "vitest";
import {
  buildItemIcs,
  calendarUid,
  createApp,
  filterItems,
  foldIcsLine,
  groupAgenda,
  hypeSignalRows,
  makeCard,
  makeSkeletons,
  minHypeFromQuery,
  renderOps,
  runSummary,
  sortItems,
  statusState,
  type ReleaseItem,
} from "../src/app";

const today = new Date(2026, 11, 14, 10, 0, 0);

const items: ReleaseItem[] = [
  {
    id: "a",
    title: "Fronteira de Órion",
    kind: "video",
    category: "movies",
    url: "https://example.com/a",
    availability: "upcoming",
    release_date: "2027-01-22",
    hype: 87,
    hype_signals: { fanbase: 9, buzz: 8, track_record: 7, pedigree: 8 },
    hype_rationale: "Franquia grande.",
    summary: "Uma piloto, uma rota; proibida.",
  },
  {
    id: "b",
    title: "A Última Cidade",
    kind: "catalog",
    category: "games",
    url: "https://example.com/b",
    availability: "upcoming",
    release_date: "2026-12-19",
    hype: 72,
  },
  {
    id: "c",
    title: "Lançada",
    kind: "article",
    category: "series",
    url: "https://example.com/c",
    availability: "released",
    release_date: "2026-11-01",
  },
  {
    id: "d",
    title: "Sem data",
    kind: "catalog",
    category: "anime",
    url: "https://example.com/d",
    availability: "upcoming",
    release_window: "2027",
    hype: 40,
  },
];

describe("hype", () => {
  it("sorts by hype with items without score last", () => {
    expect(sortItems(items, "hype").map((i) => i.id)).toEqual(["a", "b", "d", "c"]);
  });

  it("filters by minimum hype and drops items without a score", () => {
    const base = {
      kind: "all" as const,
      category: "all",
      availability: "all",
      query: "",
    };
    expect(filterItems(items, { ...base, minHype: 0 }).map((i) => i.id)).toEqual([
      "a",
      "b",
      "c",
      "d",
    ]);
    expect(filterItems(items, { ...base, minHype: 60 }).map((i) => i.id)).toEqual(["a", "b"]);
    expect(filterItems(items, { ...base, minHype: 80 }).map((i) => i.id)).toEqual(["a"]);
    expect(filterItems(items, { ...base, minHype: 1 }).map((i) => i.id)).toEqual(["a", "b", "d"]);
  });

  it("reads a valid minimum hype from the URL and ignores invalid values", () => {
    expect(minHypeFromQuery("?minhype=60")).toBe(60);
    expect(minHypeFromQuery("?minhype=80")).toBe(80);
    expect(minHypeFromQuery("?minhype=55")).toBe(0);
    expect(minHypeFromQuery("?minhype=abc")).toBe(0);
    expect(minHypeFromQuery("")).toBe(0);
  });

  it("shows the badge and the four signals", () => {
    const card = makeCard(items[0]!, document);
    expect(card.querySelector(".hype")?.textContent).toBe("🔥 87");
    expect(card.querySelector(".hype")?.getAttribute("aria-label")).toBe("Hype 87 de 100");
    const rows = hypeSignalRows(items[0]!, document)!;
    expect(rows.querySelectorAll(".signal")).toHaveLength(4);
    expect(rows.textContent).toContain("Franquia grande.");
    expect(hypeSignalRows(items[2]!, document)).toBeNull();
  });
});

describe("hype without signals", () => {
  it("explains the score instead of four empty bars", () => {
    const rows = hypeSignalRows(
      { ...items[0]!, hype_signals: { fanbase: 0, buzz: 0, track_record: 0, pedigree: 0 }, hype_rationale: "" },
      document,
    )!;
    expect(rows.querySelectorAll(".signal")).toHaveLength(0);
    expect(rows.textContent).toContain("Por que hype 87");
    expect(rows.textContent).toContain("proximidade da estreia");
  });
});

describe("card details", () => {
  it("builds the details only when opened", () => {
    const card = makeCard(items[0]!, document);
    const details = card.querySelector<HTMLDetailsElement>(".card-details")!;
    expect(details.querySelector(".details-body")).toBeNull();
    details.querySelector("summary")!.click();
    expect(details.querySelectorAll(".details-body")).toHaveLength(1);
    expect(details.textContent).toContain("Por que hype 87");
    // Abrir de novo nao duplica o conteudo.
    details.querySelector("summary")!.click();
    details.querySelector("summary")!.click();
    expect(details.querySelectorAll(".details-body")).toHaveLength(1);
  });

  it("sizes the signal bars without inline styles", () => {
    const rows = hypeSignalRows(items[0]!, document)!;
    const fill = rows.querySelector<HTMLElement>(".signal-bar span")!;
    expect(fill.dataset.value).toBe("9");
    expect(fill.getAttribute("style")).toBeNull();
  });
});

describe("loading and status states", () => {
  it("shows skeletons only until the first load", async () => {
    document.body.innerHTML = `
      <p id="result-count"></p>
      <input id="search" /><select id="category"><option value="all">x</option></select>
      <select id="availability"><option value="all">x</option></select>
      <select id="min-hype"><option value="0">0</option></select>
      <select id="sort"><option value="soon">x</option></select>
      <button id="reset-filters"></button><span id="updated-at"></span><button id="refresh"></button>
      <div id="status"><p id="status-text"></p><button id="retry"></button></div>
      <div id="cards"></div>`;
    let resolve: (value: unknown) => void = () => {};
    const fetchImpl = vi.fn(() => new Promise((r) => (resolve = r)));
    const app = createApp(document, { fetchImpl: fetchImpl as never });
    const loading = app.loadItems();
    const cards = document.querySelector<HTMLDivElement>("#cards")!;
    expect(cards.querySelectorAll(".card-skeleton")).toHaveLength(6);
    expect(cards.querySelector(".card-skeleton")!.getAttribute("aria-hidden")).toBe("true");
    expect(document.querySelector<HTMLElement>("#status")!.dataset.state).toBe("loading");
    resolve({ ok: true, json: async () => ({ items }) });
    await loading;
    expect(cards.querySelectorAll(".card-skeleton")).toHaveLength(0);
    expect(cards.querySelectorAll(".card")).toHaveLength(4);
    expect(cards.getAttribute("aria-busy")).toBe("false");
  });

  it("names each status state", () => {
    const base = { hasLoaded: false, isLoading: false, loadError: false };
    expect(statusState({ ...base, isLoading: true }, { total: 0 })).toBe("loading");
    expect(statusState({ ...base, loadError: true }, { total: 3 })).toBe("error");
    expect(statusState({ ...base, hasLoaded: true }, { total: 0 })).toBe("empty");
    expect(statusState({ ...base, hasLoaded: true }, { total: 3 })).toBe("filtered");
    expect(makeSkeletons(2, document)).toHaveLength(2);
  });
});

describe("agenda", () => {
  it("groups only future exact dates by month, in order", () => {
    const groups = groupAgenda(items, today);
    expect(groups.map((g) => g.label)).toEqual(["Dezembro de 2026", "Janeiro de 2027"]);
    expect(groups.flatMap((g) => g.entries.map((e) => e.item.id))).toEqual(["b", "a"]);
  });

  it("builds an all-day event with escaped text and a reminder", () => {
    const ics = buildItemIcs(items[0]!, "2027-01-22", new Date("2026-12-14T10:00:00Z"));
    expect(ics).toContain("DTSTART;VALUE=DATE:20270122\r\n");
    expect(ics).toContain("DTEND;VALUE=DATE:20270123\r\n");
    expect(ics).toContain("DESCRIPTION:Uma piloto\\, uma rota\\; proibida.");
    expect(ics).toContain("TRIGGER:-P1D");
    expect(ics).toContain("DTSTAMP:20261214T100000Z");
  });

  it("uses the same UID and summary as the /api/calendar.ics feed", () => {
    const ics = buildItemIcs(
      { ...items[0]!, id: "steam:123/x y", why_it_matters: "Vale a pena." },
      "2027-01-22",
    );
    // src/release_radar/ics.py calendar_uid(): baixar e assinar nao duplica o evento.
    expect(calendarUid({ id: "steam:123/x y", url: "" })).toBe("steam-123-x-y@release-radar");
    expect(ics).toContain("UID:steam-123-x-y@release-radar\r\n");
    expect(ics).toContain("SUMMARY:Filme: Fronteira de Órion\r\n");
    expect(ics).toContain("Vale a pena.");
  });

  it("folds long lines at 75 octets without splitting UTF-8", () => {
    const encoder = new TextEncoder();
    const folded = foldIcsLine("DESCRIPTION:" + "é".repeat(80));
    const chunks = folded.split("\r\n");
    expect(chunks.length).toBeGreaterThan(1);
    for (const chunk of chunks) expect(encoder.encode(chunk).length).toBeLessThanOrEqual(75);
    expect(chunks.slice(1).every((chunk) => chunk.startsWith(" "))).toBe(true);
    expect(chunks.map((c, i) => (i ? c.slice(1) : c)).join("")).toBe(
      "DESCRIPTION:" + "é".repeat(80),
    );
  });

  it("switches between list and agenda views", async () => {
    document.body.innerHTML = `
      <p id="result-count"></p>
      <input id="search" /><select id="category"><option value="all">x</option></select>
      <select id="availability"><option value="all">x</option></select>
      <select id="min-hype"><option value="0">0</option></select>
      <select id="sort"><option value="soon">x</option></select>
      <button id="reset-filters"></button><span id="updated-at"></span><button id="refresh"></button>
      <div id="status"><p id="status-text"></p><button id="retry"></button></div>
      <button id="view-list" aria-pressed="true"></button>
      <button id="view-agenda" aria-pressed="false"></button>
      <div id="subscribe" hidden><a id="subscribe-webcal" href="/api/calendar.ics"></a></div>
      <div id="cards"></div><div id="agenda" hidden></div>`;
    const fetchImpl = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items }) });
    const app = createApp(document, { fetchImpl, now: () => today });
    await app.loadItems();
    expect(document.querySelectorAll(".card")).toHaveLength(4);
    document.querySelector<HTMLButtonElement>("#view-agenda")!.click();
    expect(document.querySelector<HTMLDivElement>("#cards")!.hidden).toBe(true);
    expect(document.querySelector<HTMLDivElement>("#subscribe")!.hidden).toBe(false);
    expect(document.querySelectorAll(".agenda-row")).toHaveLength(2);
    expect(document.querySelector("#view-agenda")!.getAttribute("aria-pressed")).toBe("true");
    document.querySelector<HTMLButtonElement>("#view-list")!.click();
    expect(document.querySelector<HTMLDivElement>("#agenda")!.hidden).toBe(true);
  });
});

describe("status", () => {
  it("summarizes a round and lists the queue with a retry button", () => {
    expect(runSummary({ posted: 2, analyzed: 9, failed: 1 })).toBe(
      "2 publicados · 9 analisados · 1 falhas",
    );
    expect(runSummary({ aborted: "llm_unavailable" })).toBe("Interrompida (llm_unavailable)");
    // Sem rede: nenhuma fonte respondeu, e isso precisa aparecer no resumo.
    expect(runSummary({ posted: 0, analyzed: 0, source_errors: { steam: 1, "@IGN": 1 } })).toBe(
      "0 publicados · 0 analisados · 2 fontes falharam",
    );
    const target = document.createElement("div");
    const onRetry = vi.fn();
    renderOps(
      target,
      {
        runs: [{ finished_at: null, dry_run: false, stats: { posted: 1, analyzed: 3 } }],
        sources: [
          {
            source: "youtube",
            history: [
              { finished_at: null, ok: true, found: 4 },
              { finished_at: null, ok: false, found: 0 },
            ],
            consecutive_failures: 1,
            last_found: 0,
          },
        ],
      },
      [{ id: "x", title: "<b>Maré</b>", attempts: 2, error: "429" }],
      document,
      onRetry,
    );
    expect(target.querySelector(".dot-state.err")).not.toBeNull();
    expect(target.querySelectorAll(".spark i.x")).toHaveLength(1);
    expect(target.querySelector("li")?.textContent).toBe("<b>Maré</b> · 2 tentativas · 429");
    expect(target.querySelector("li b")).toBeNull();
    target.querySelector<HTMLButtonElement>("button")!.click();
    expect(onRetry).toHaveBeenCalledOnce();
  });
});
