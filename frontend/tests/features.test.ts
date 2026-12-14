import { describe, expect, it, vi } from "vitest";
import {
  buildItemIcs,
  createApp,
  groupAgenda,
  hypeSignalRows,
  makeCard,
  renderOps,
  runSummary,
  sortItems,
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

  it("switches between list and agenda views", async () => {
    document.body.innerHTML = `
      <p id="result-count"></p>
      <input id="search" /><select id="category"><option value="all">x</option></select>
      <select id="availability"><option value="all">x</option></select>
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
