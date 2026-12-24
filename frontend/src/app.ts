export type LinkKind = "video" | "article" | "catalog";
export type Category = "movies" | "series" | "games" | "anime";
export type Availability = "upcoming" | "released" | "unconfirmed";
export type TabKind = LinkKind | "all";

export interface ReleaseItem {
  id?: string | null;
  source?: string | null;
  kind: string;
  content_type?: string | null;
  title: string;
  url: string;
  channel?: string | null;
  category: string;
  thumbnail?: string | null;
  summary?: string | null;
  release_window?: string | null;
  release_date?: string | null;
  availability?: string | null;
  why_it_matters?: string | null;
  platforms?: string[] | null;
  posted_at?: string | null;
  hype?: number | null;
  hype_signals?: Partial<Record<HypeSignal, number>> | null;
  hype_rationale?: string | null;
}

export type HypeSignal = "fanbase" | "buzz" | "track_record" | "pedigree";
export type SortMode = "soon" | "recent" | "hype";
export type ViewMode = "list" | "agenda";

export interface AgendaGroup {
  label: string;
  entries: { item: ReleaseItem; day: string }[];
}

export interface ReleasesResponse {
  items: ReleaseItem[];
}

export interface FilterState {
  kind: TabKind;
  category: string;
  availability: string;
  minHype: number;
  query: string;
}

export interface LoadState {
  hasLoaded: boolean;
  isLoading: boolean;
  loadError: boolean;
}

export interface AppSnapshot extends LoadState {
  items: ReleaseItem[];
  selectedKind: TabKind;
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface AppOptions {
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  now?: () => Date;
}

export interface AppController {
  loadItems: () => Promise<void>;
  render: () => void;
  resetFilters: () => void;
  getState: () => AppSnapshot;
}

const kindLabels: Record<LinkKind, string> = {
  video: "YouTube",
  article: "Artigo",
  catalog: "Página oficial",
};

// Rotulo do que o video e de fato: trailer de lancamento nunca se mistura com clipe.
const contentLabels: Record<string, string> = {
  trailer: "Trailer",
  teaser: "Teaser",
  announcement: "Anúncio",
  video: "Vídeo",
};

const FRESH_MS = 48 * 60 * 60 * 1000;

const categoryLabels: Record<Category, string> = {
  movies: "Filmes",
  series: "Séries",
  games: "Jogos",
  anime: "Animes",
};

const availabilityLabels: Record<Availability, string> = {
  upcoming: "Vai estrear",
  released: "Já disponível",
  unconfirmed: "A confirmar",
};

const linkActions: Record<LinkKind, string> = {
  video: "Assistir",
  article: "Ler artigo",
  catalog: "Ver página",
};

const hypeSignalLabels: Record<HypeSignal, string> = {
  fanbase: "Base de fãs",
  buzz: "Buzz",
  track_record: "Histórico",
  pedigree: "Pedigree",
};

export const DEFAULT_SORT: SortMode = "soon";

/** Niveis do filtro de relevancia; espelham as faixas de hype_badge() no backend. */
export const HYPE_THRESHOLDS = [0, 20, 40, 60, 80] as const;

const placeholderWindow = /^(desconhecid[oa]|a definir|unknown)$/i;
const isoDate = /^\d{4}-\d{2}-\d{2}$/;

function isOneOf<T extends string>(value: unknown, options: readonly T[]): value is T {
  return typeof value === "string" && (options as readonly string[]).includes(value);
}

export function isLinkKind(value: unknown): value is LinkKind {
  return isOneOf(value, Object.keys(kindLabels) as LinkKind[]);
}

export function isCategory(value: unknown): value is Category {
  return isOneOf(value, Object.keys(categoryLabels) as Category[]);
}

export function isAvailability(value: unknown): value is Availability {
  return isOneOf(value, Object.keys(availabilityLabels) as Availability[]);
}

export function isTabKind(value: unknown): value is TabKind {
  return value === "all" || isLinkKind(value);
}

export function isReleasesResponse(value: unknown): value is ReleasesResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    Array.isArray((value as { items?: unknown }).items)
  );
}

export function safeUrl(value: unknown): string | null {
  if (typeof value !== "string" || value === "") return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

export function normalize(value: unknown): string {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("pt-BR");
}

export function categoryLabel(category: string): string {
  return isCategory(category) ? categoryLabels[category] : category;
}

export function resolveAvailability(value: unknown): Availability {
  return isAvailability(value) ? value : "unconfirmed";
}

export function releaseWindow(item: Pick<ReleaseItem, "release_date" | "release_window">): string {
  const value = String(item.release_date || item.release_window || "").trim();
  if (!value || placeholderWindow.test(value)) return "Data a confirmar";
  if (isoDate.test(value)) {
    const date = new Date(`${value}T12:00:00Z`);
    if (
      !Number.isNaN(date.valueOf()) &&
      date.toISOString().slice(0, 10) === value
    ) {
      return new Intl.DateTimeFormat("pt-BR", {
        dateStyle: "medium",
        timeZone: "UTC",
      }).format(date);
    }
  }
  return value;
}

export function isFresh(item: Pick<ReleaseItem, "posted_at">, nowMs: number = Date.now()): boolean {
  const posted = Date.parse(item.posted_at ?? "");
  return Number.isFinite(posted) && nowMs - posted < FRESH_MS;
}

export function sortByNearestPremiere(items: readonly ReleaseItem[]): ReleaseItem[] {
  const day = (item: ReleaseItem): string =>
    resolveAvailability(item.availability) === "upcoming" && isoDate.test(item.release_date ?? "")
      ? (item.release_date as string)
      : "9999-99-99";
  return [...items].sort((a, b) => day(a).localeCompare(day(b)));
}

export function hypeOf(item: Pick<ReleaseItem, "hype">): number | null {
  const value = item.hype;
  return typeof value === "number" && Number.isFinite(value)
    ? Math.max(0, Math.min(100, Math.round(value)))
    : null;
}

export function sortByHype(items: readonly ReleaseItem[]): ReleaseItem[] {
  return [...items].sort((a, b) => (hypeOf(b) ?? -1) - (hypeOf(a) ?? -1));
}

export function sortItems(items: readonly ReleaseItem[], mode: string): ReleaseItem[] {
  if (mode === "soon") return sortByNearestPremiere(items);
  if (mode === "hype") return sortByHype(items);
  return [...items];
}

/** Dia da estreia quando ela e futura e exata; janela vaga ("2027") nao entra na agenda. */
export function premiereDay(item: ReleaseItem, today: Date): string | null {
  const day = item.release_date ?? "";
  if (resolveAvailability(item.availability) !== "upcoming" || !isoDate.test(day)) return null;
  return day > localIsoDate(today) ? day : null;
}

export function localIsoDate(date: Date): string {
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function groupAgenda(items: readonly ReleaseItem[], today: Date): AgendaGroup[] {
  const month = new Intl.DateTimeFormat("pt-BR", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  const groups = new Map<string, AgendaGroup>();
  const dated = items
    .map((item) => ({ item, day: premiereDay(item, today) }))
    .filter((entry): entry is { item: ReleaseItem; day: string } => entry.day !== null)
    .sort((a, b) => a.day.localeCompare(b.day));
  for (const entry of dated) {
    const key = entry.day.slice(0, 7);
    let group = groups.get(key);
    if (!group) {
      const label = month.format(new Date(`${key}-15T12:00:00Z`));
      group = { label: label.charAt(0).toLocaleUpperCase("pt-BR") + label.slice(1), entries: [] };
      groups.set(key, group);
    }
    group.entries.push(entry);
  }
  return [...groups.values()];
}

function icsText(value: string): string {
  return value
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r?\n/g, "\\n");
}

const icsCategoryLabels: Record<Category, string> = {
  movies: "Filme",
  series: "Série",
  games: "Jogo",
  anime: "Anime",
};

/** Mesmo UID do feed /api/calendar.ics: baixar o evento e assinar a agenda nao duplica. */
export function calendarUid(item: Pick<ReleaseItem, "id" | "url">): string {
  return `${(item.id || item.url).replace(/[^A-Za-z0-9._-]/g, "-")}@release-radar`;
}

/** RFC 5545: linhas de ate 75 octetos, sem partir um caractere UTF-8 ao meio. */
export function foldIcsLine(line: string): string {
  const encoder = new TextEncoder();
  const out: string[] = [];
  let current = "";
  for (const char of line) {
    const limit = out.length ? 74 : 75;
    if (encoder.encode(current + char).length > limit) {
      out.push(current);
      current = char;
    } else {
      current += char;
    }
  }
  out.push(current);
  return out.join("\r\n ");
}

/** Um evento de dia inteiro, com lembrete na vespera, para "Adicionar ao calendario". */
export function buildItemIcs(item: ReleaseItem, day: string, now: Date = new Date()): string {
  const compact = day.replace(/-/g, "");
  const next = new Date(`${day}T12:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  const end = next.toISOString().slice(0, 10).replace(/-/g, "");
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Release Radar//Agenda de estreias//PT-BR",
    "BEGIN:VEVENT",
    `UID:${calendarUid(item)}`,
    `DTSTAMP:${stamp}`,
    `DTSTART;VALUE=DATE:${compact}`,
    `DTEND;VALUE=DATE:${end}`,
    `SUMMARY:${icsText(`${isCategory(item.category) ? icsCategoryLabels[item.category] : "Estreia"}: ${item.title}`)}`,
    "TRANSP:TRANSPARENT",
  ];
  const description = [item.summary, item.why_it_matters].filter(Boolean).join("\n\n");
  if (description) lines.push(`DESCRIPTION:${icsText(description)}`);
  const url = safeUrl(item.url);
  if (url) lines.push(`URL:${icsText(url)}`);
  lines.push(
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${icsText(`Amanhã estreia ${item.title}`)}`,
    "TRIGGER:-P1D",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
  );
  return lines.map(foldIcsLine).join("\r\n") + "\r\n";
}

export function minHypeFromQuery(search: string): number {
  const raw = new URLSearchParams(search).get("minhype");
  if (raw === null) return 0;
  const value = Number(raw);
  return (HYPE_THRESHOLDS as readonly number[]).includes(value) ? value : 0;
}

export function filterItems(items: readonly ReleaseItem[], filters: FilterState): ReleaseItem[] {
  const query = normalize(filters.query.trim());
  const minHype = Number.isFinite(filters.minHype) ? filters.minHype : 0;
  return items.filter(
    (item) =>
      (filters.kind === "all" || item.kind === filters.kind) &&
      (filters.category === "all" || item.category === filters.category) &&
      (filters.availability === "all" ||
        resolveAvailability(item.availability) === filters.availability) &&
      (minHype <= 0 || (hypeOf(item) ?? -1) >= minHype) &&
      normalize(`${item.title} ${item.channel ?? ""} ${categoryLabel(item.category)}`).includes(
        query,
      ),
  );
}

export function countLabel(visibleCount: number, totalCount: number, state: LoadState): string {
  if (state.hasLoaded) {
    return `${visibleCount} de ${totalCount} ${totalCount === 1 ? "link" : "links"}`;
  }
  return state.isLoading ? "Carregando…" : "Indisponível";
}

export function statusMessage(
  state: LoadState,
  counts: { visible: number; total: number },
): string | null {
  if (state.loadError) {
    return "Não foi possível carregar os links. Tente novamente; seus filtros serão mantidos.";
  }
  if (state.isLoading && !state.hasLoaded) return "Buscando novidades…";
  if (counts.visible > 0) return null;
  return counts.total
    ? "Nada por aqui com esses filtros. Tente outra busca ou use Limpar filtros."
    : "Ainda não há lançamentos publicados. As próximas descobertas aparecerão aqui.";
}

export type StatusState = "loading" | "error" | "empty" | "filtered";

/** Qual estado o aviso mostra, para o CSS dar icone e cor a cada um. */
export function statusState(state: LoadState, counts: { total: number }): StatusState {
  if (state.loadError) return "error";
  if (state.isLoading && !state.hasLoaded) return "loading";
  return counts.total ? "filtered" : "empty";
}

/** Cartoes-fantasma enquanto a primeira carga nao chega: a grade nao "pula" ao carregar. */
export function makeSkeletons(count: number, doc: Document = document): HTMLElement[] {
  return Array.from({ length: count }, () => {
    const card = doc.createElement("div");
    card.className = "card-skeleton";
    card.setAttribute("aria-hidden", "true");
    for (const part of ["sk-thumb", "sk-line short", "sk-line", "sk-line", "sk-line half"]) {
      const block = doc.createElement("span");
      block.className = part;
      card.append(block);
    }
    return card;
  });
}

export function detailParagraph(title: string, text: string, doc: Document = document): HTMLElement {
  const section = doc.createElement("div");
  const heading = doc.createElement("h4");
  heading.textContent = title;
  const paragraph = doc.createElement("p");
  paragraph.textContent = text;
  section.append(heading, paragraph);
  return section;
}

export function makeCard(item: ReleaseItem, doc: Document = document): HTMLElement {
  const article = doc.createElement("article");
  article.className = "card";
  const thumb = doc.createElement("div");
  thumb.className = "thumb";
  const badge = doc.createElement("span");
  badge.className = "kind";
  badge.textContent =
    contentLabels[item.content_type ?? ""] ?? (isLinkKind(item.kind) ? kindLabels[item.kind] : "Link");
  const fallback = () => {
    thumb.classList.add("thumb-fallback");
    const mark = doc.createElement("span");
    mark.className = "radar-mark";
    mark.setAttribute("aria-hidden", "true");
    thumb.replaceChildren(mark, badge);
  };
  const imgUrl = safeUrl(item.thumbnail);
  if (imgUrl?.startsWith("https:")) {
    const img = doc.createElement("img");
    img.src = imgUrl;
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 320;
    img.height = 180;
    img.referrerPolicy = "no-referrer";
    img.onerror = fallback;
    thumb.append(img, badge);
  } else {
    fallback();
  }
  const body = doc.createElement("div");
  body.className = "card-body";
  const meta = doc.createElement("div");
  meta.className = "meta";
  const category = doc.createElement("span");
  category.textContent = isCategory(item.category) ? categoryLabels[item.category] : "Novidade";
  const dot = doc.createElement("span");
  dot.className = "dot";
  dot.textContent = "•";
  const channel = doc.createElement("span");
  channel.textContent = item.channel || "Fonte original";
  meta.append(category, dot, channel);
  const hype = hypeOf(item);
  if (hype !== null) {
    const badge = doc.createElement("span");
    badge.className = "hype";
    badge.textContent = `🔥 ${hype}`;
    badge.title = "Hype Score de 0 a 100";
    badge.setAttribute("aria-label", `Hype ${hype} de 100`);
    meta.append(badge);
  }
  if (isFresh(item)) {
    const fresh = doc.createElement("span");
    fresh.className = "fresh";
    fresh.textContent = "Novo";
    meta.append(fresh);
  }
  const title = doc.createElement("h3");
  title.textContent = item.title;
  const state = resolveAvailability(item.availability);
  const availability = doc.createElement("span");
  availability.className = `availability ${state}`;
  availability.textContent = availabilityLabels[state];
  const summary = doc.createElement("p");
  summary.className = "summary";
  summary.textContent = item.summary || "Veja os detalhes na fonte original.";
  const bottom = doc.createElement("div");
  bottom.className = "card-bottom";
  const windowLabel = doc.createElement("span");
  windowLabel.className = "window";
  windowLabel.textContent = `${state === "released" ? "Lançamento" : "Estreia"}: ${releaseWindow(item)}`;
  const url = safeUrl(item.url);
  const link = doc.createElement(url ? "a" : "span");
  link.className = "card-link";
  if (url) {
    const typed = item.content_type === "trailer" || item.content_type === "teaser";
    const action =
      item.kind === "video" && typed
        ? `Assistir ${(contentLabels[item.content_type ?? ""] ?? "").toLowerCase()}`
        : isLinkKind(item.kind)
          ? linkActions[item.kind]
          : "Abrir fonte";
    link.textContent = `${action} ↗`;
    link.setAttribute("href", url);
    link.setAttribute("target", "_blank");
    link.setAttribute("rel", "noopener noreferrer");
    link.setAttribute("aria-label", `${action}: ${item.title} (nova aba)`);
  } else {
    link.textContent = "Link indisponível";
  }
  bottom.append(windowLabel, link);
  body.append(meta, title, availability, summary);
  const hasSignals = hypeOf(item) !== null && Boolean(item.hype_signals);
  if (item.summary || item.why_it_matters || item.platforms?.length || hasSignals) {
    const details = doc.createElement("details");
    details.className = "card-details";
    const toggle = doc.createElement("summary");
    toggle.textContent = "Ver detalhes";
    details.append(toggle);
    // O conteudo so e montado na primeira abertura: com 120 cartoes, metade dos nos
    // do DOM eram detalhes que quase ninguem abre.
    const fill = (): void => {
      if (details.childElementCount > 1) return;
      const content = doc.createElement("div");
      content.className = "details-body";
      if (item.summary) content.append(detailParagraph("Sobre a obra", item.summary, doc));
      if (item.why_it_matters) {
        content.append(detailParagraph("Por que acompanhar", item.why_it_matters, doc));
      }
      if (Array.isArray(item.platforms) && item.platforms.length) {
        content.append(detailParagraph("Onde assistir ou jogar", item.platforms.join(", "), doc));
      }
      const signals = hypeSignalRows(item, doc);
      if (signals) content.append(signals);
      details.append(content);
    };
    toggle.addEventListener("click", fill);
    details.addEventListener("toggle", () => {
      if (details.open) fill();
    });
    body.append(details);
  }
  body.append(bottom);
  article.append(thumb, body);
  return article;
}

export function hypeSignalRows(item: ReleaseItem, doc: Document = document): HTMLElement | null {
  const signals = item.hype_signals;
  const hype = hypeOf(item);
  if (hype === null || !signals) return null;
  const section = doc.createElement("div");
  section.className = "hype-why";
  const heading = doc.createElement("h4");
  heading.textContent = `Por que hype ${hype}`;
  section.append(heading);
  const keys = Object.keys(hypeSignalLabels) as HypeSignal[];
  // Sem LLM (heuristico) os quatro sinais vem zerados: quatro barras vazias nao explicam
  // nada, entao diz de onde veio a nota.
  if (keys.every((key) => !(Number(signals[key] ?? 0) > 0))) {
    const note = doc.createElement("p");
    note.textContent =
      item.hype_rationale ||
      "A análise não avaliou base de fãs, buzz, histórico nem pedigree; a nota vem do tipo de anúncio e da proximidade da estreia.";
    section.append(note);
    return section;
  }
  for (const key of keys) {
    const raw = Number(signals[key] ?? 0);
    const value = Number.isFinite(raw) ? Math.max(0, Math.min(10, Math.round(raw))) : 0;
    const row = doc.createElement("div");
    row.className = "signal";
    const label = doc.createElement("span");
    label.textContent = hypeSignalLabels[key];
    const bar = doc.createElement("span");
    bar.className = "signal-bar";
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", `${hypeSignalLabels[key]}: ${value} de 10`);
    const fill = doc.createElement("span");
    // Largura pelo CSS ([data-value]): sem estilo inline, compativel com a CSP.
    fill.dataset.value = String(value);
    bar.append(fill);
    const number = doc.createElement("span");
    number.textContent = String(value);
    number.setAttribute("aria-hidden", "true");
    row.append(label, bar, number);
    section.append(row);
  }
  if (item.hype_rationale) {
    const why = doc.createElement("p");
    why.textContent = item.hype_rationale;
    section.append(why);
  }
  return section;
}

export function makeAgenda(
  groups: readonly AgendaGroup[],
  doc: Document = document,
  now: () => Date = () => new Date(),
): DocumentFragment {
  const fragment = doc.createDocumentFragment();
  const weekday = new Intl.DateTimeFormat("pt-BR", { weekday: "short", timeZone: "UTC" });
  for (const group of groups) {
    const section = doc.createElement("section");
    section.className = "agenda-month";
    const heading = doc.createElement("h2");
    heading.textContent = group.label;
    const list = doc.createElement("ul");
    for (const { item, day } of group.entries) {
      const row = doc.createElement("li");
      row.className = "agenda-row";
      const date = doc.createElement("span");
      date.className = "agenda-day";
      const number = doc.createElement("strong");
      number.textContent = String(Number(day.slice(8, 10)));
      const name = doc.createElement("small");
      name.textContent = weekday.format(new Date(`${day}T12:00:00Z`)).replace(".", "");
      date.append(number, name);
      const info = doc.createElement("div");
      info.className = "agenda-info";
      const title = doc.createElement("h3");
      title.textContent = item.title;
      const meta = doc.createElement("p");
      meta.textContent = [categoryLabel(item.category), item.channel || ""]
        .filter(Boolean)
        .join(" · ");
      info.append(title, meta);
      const add = doc.createElement("button");
      add.type = "button";
      add.className = "refresh-button add-calendar";
      add.textContent = "+ Calendário";
      add.setAttribute("aria-label", `Adicionar ${item.title} ao calendário`);
      add.addEventListener("click", () => {
        const blob = new Blob([buildItemIcs(item, day, now())], { type: "text/calendar" });
        const link = doc.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `${day}-${normalize(item.title).replace(/[^a-z0-9]+/g, "-")}.ics`;
        doc.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        add.textContent = "✓ No calendário";
      });
      row.append(date, info, add);
      list.append(row);
    }
    section.append(heading, list);
    fragment.append(section);
  }
  return fragment;
}

function queryRequired<T extends Element>(doc: ParentNode, selector: string): T {
  const element = doc.querySelector<T>(selector);
  if (!element) throw new Error(`Elemento ausente: ${selector}`);
  return element;
}

export function createApp(doc: Document, options: AppOptions = {}): AppController {
  const fetchImpl =
    options.fetchImpl ??
    ((input: string, init?: RequestInit): Promise<Response> => globalThis.fetch(input, init));
  const timeoutMs = options.timeoutMs ?? 15000;
  const now = options.now ?? ((): Date => new Date());

  const cards = queryRequired<HTMLDivElement>(doc, "#cards");
  const status = queryRequired<HTMLDivElement>(doc, "#status");
  const statusText = queryRequired<HTMLParagraphElement>(doc, "#status-text");
  const retry = queryRequired<HTMLButtonElement>(doc, "#retry");
  const refresh = queryRequired<HTMLButtonElement>(doc, "#refresh");
  const updatedAt = queryRequired<HTMLSpanElement>(doc, "#updated-at");
  const count = queryRequired<HTMLParagraphElement>(doc, "#result-count");
  const search = queryRequired<HTMLInputElement>(doc, "#search");
  const categorySelect = queryRequired<HTMLSelectElement>(doc, "#category");
  const availabilitySelect = queryRequired<HTMLSelectElement>(doc, "#availability");
  const minHypeSelect = queryRequired<HTMLSelectElement>(doc, "#min-hype");
  const sortSelect = queryRequired<HTMLSelectElement>(doc, "#sort");
  minHypeSelect.value = String(minHypeFromQuery(doc.location?.search ?? ""));
  const resetButton = queryRequired<HTMLButtonElement>(doc, "#reset-filters");
  const tabs = Array.from(doc.querySelectorAll<HTMLButtonElement>(".tab"));
  // Opcionais: a agenda e o status so existem no painel completo.
  const agenda = doc.querySelector<HTMLDivElement>("#agenda");
  const viewList = doc.querySelector<HTMLButtonElement>("#view-list");
  const viewAgenda = doc.querySelector<HTMLButtonElement>("#view-agenda");
  const subscribe = doc.querySelector<HTMLDivElement>("#subscribe");
  const subscribeWebcal = doc.querySelector<HTMLAnchorElement>("#subscribe-webcal");
  const filters = doc.querySelector<HTMLDetailsElement>("#filters");
  const ops = doc.querySelector<HTMLDetailsElement>("#ops");
  const opsBody = doc.querySelector<HTMLDivElement>("#ops-body");
  let view: ViewMode = "list";

  let items: ReleaseItem[] = [];
  let selectedKind: TabKind = "all";
  let isLoading = false;
  let hasLoaded = false;
  let loadError = false;
  let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null;
  const cardCache = new Map<string, HTMLElement>();

  function getItemKey(item: ReleaseItem, index: number): string {
    return item.id || item.url || `item-${index}`;
  }

  function loadState(): LoadState {
    return { hasLoaded, isLoading, loadError };
  }

  function currentFilters(): FilterState {
    return {
      kind: selectedKind,
      category: categorySelect.value,
      availability: availabilitySelect.value,
      minHype: Number(minHypeSelect.value) || 0,
      query: search.value,
    };
  }

  function render(): void {
    const visible = filterItems(items, currentFilters());
    const ordered = sortItems(visible, sortSelect.value);
    const showAgenda = view === "agenda" && agenda !== null;
    cards.hidden = showAgenda;
    if (agenda) {
      agenda.hidden = !showAgenda;
      if (showAgenda) {
        const groups = groupAgenda(visible, now());
        agenda.replaceChildren(
          groups.length
            ? makeAgenda(groups, doc, now)
            : Object.assign(doc.createElement("p"), {
                className: "agenda-empty",
                textContent: "Nenhuma estreia com data marcada para esses filtros.",
              }),
        );
      }
    }
    if (subscribe) subscribe.hidden = !showAgenda;
    viewList?.setAttribute("aria-pressed", String(!showAgenda));
    viewAgenda?.setAttribute("aria-pressed", String(showAgenda));
    const orderedCards = ordered.map((item, index) => {
      const key = getItemKey(item, index);
      let card = cardCache.get(key);
      if (!card) {
        card = makeCard(item, doc);
        cardCache.set(key, card);
      }
      return card;
    });
    const firstLoad = isLoading && !hasLoaded;
    cards.replaceChildren(...(firstLoad ? makeSkeletons(6, doc) : orderedCards));
    cards.setAttribute("aria-busy", String(isLoading));
    count.textContent = countLabel(visible.length, items.length, loadState());
    refresh.disabled = isLoading;
    refresh.textContent = isLoading ? "Atualizando…" : "Atualizar";
    retry.hidden = !loadError;
    retry.disabled = isLoading;
    const message = statusMessage(loadState(), {
      visible: visible.length,
      total: items.length,
    });
    status.hidden = message === null;
    status.dataset.state = statusState(loadState(), { total: items.length });
    if (message !== null) statusText.textContent = message;
    for (const tab of tabs) {
      const active = tab.dataset.kind === selectedKind;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-pressed", String(active));
    }
  }

  async function loadItems(): Promise<void> {
    if (isLoading) return;
    isLoading = true;
    loadError = false;
    render();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetchImpl("/api/releases", { signal: controller.signal });
      if (!response.ok) throw new Error("Falha na API");
      const data: unknown = await response.json();
      if (!isReleasesResponse(data)) throw new Error("Resposta inválida");
      items = data.items;
      cardCache.clear();
      hasLoaded = true;
      updatedAt.textContent = `Atualizado às ${new Intl.DateTimeFormat("pt-BR", { timeStyle: "short" }).format(now())}`;
    } catch {
      loadError = true;
    } finally {
      clearTimeout(timeout);
      isLoading = false;
      render();
    }
  }

  function resetFilters(): void {
    if (searchDebounceTimer !== null) {
      clearTimeout(searchDebounceTimer);
      searchDebounceTimer = null;
    }
    selectedKind = "all";
    categorySelect.value = "all";
    availabilitySelect.value = "all";
    minHypeSelect.value = "0";
    sortSelect.value = DEFAULT_SORT;
    search.value = "";
    render();
    count.tabIndex = -1;
    count.focus();
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => {
      selectedKind = isTabKind(tab.dataset.kind) ? tab.dataset.kind : "all";
      render();
    });
  }
  search.addEventListener("input", () => {
    if (searchDebounceTimer !== null) {
      clearTimeout(searchDebounceTimer);
    }
    searchDebounceTimer = setTimeout(() => {
      searchDebounceTimer = null;
      render();
    }, 200);
  });
  categorySelect.addEventListener("change", render);
  availabilitySelect.addEventListener("change", render);
  minHypeSelect.addEventListener("change", render);
  sortSelect.addEventListener("change", render);
  resetButton.addEventListener("click", resetFilters);
  refresh.addEventListener("click", loadItems);
  retry.addEventListener("click", loadItems);
  viewList?.addEventListener("click", () => {
    view = "list";
    render();
  });
  viewAgenda?.addEventListener("click", () => {
    view = "agenda";
    render();
  });
  if (subscribeWebcal && doc.location?.host) {
    subscribeWebcal.href = `webcal://${doc.location.host}/api/calendar.ics`;
  }
  // No desktop os filtros cabem abertos; no celular ficam recolhidos para a lista
  // aparecer na primeira tela.
  const view0 = doc.defaultView;
  if (filters && view0?.matchMedia?.("(min-width: 861px)").matches) filters.open = true;
  if (ops && opsBody) {
    ops.addEventListener("toggle", () => {
      if (ops.open) void loadOps(opsBody, fetchImpl, doc);
    });
  }

  return {
    loadItems,
    render,
    resetFilters,
    getState: () => ({ items: [...items], selectedKind, ...loadState() }),
  };
}

export interface SourceHealth {
  source: string;
  history: { finished_at: string | null; ok: boolean; found: number }[];
  consecutive_failures: number;
  last_found: number;
}

export interface RunsResponse {
  runs: { finished_at: string | null; dry_run: boolean; stats: Record<string, unknown> }[];
  sources: SourceHealth[];
}

export interface DeliveryItem {
  id: string;
  title: string;
  attempts: number;
  error: string;
}

export function runSummary(stats: Record<string, unknown>): string {
  const n = (key: string): number => Number(stats[key] ?? 0) || 0;
  if (stats.aborted) return `Interrompida (${String(stats.aborted)})`;
  const parts = [`${n("posted")} publicados`, `${n("analyzed")} analisados`];
  if (n("failed")) parts.push(`${n("failed")} falhas`);
  const sourceErrors =
    stats.source_errors && typeof stats.source_errors === "object"
      ? Object.keys(stats.source_errors).length
      : 0;
  if (sourceErrors) {
    parts.push(`${sourceErrors} ${sourceErrors === 1 ? "fonte falhou" : "fontes falharam"}`);
  }
  if (n("delivery_pending")) parts.push(`${n("delivery_pending")} na fila`);
  return parts.join(" · ");
}

function el<K extends keyof HTMLElementTagNameMap>(
  doc: Document,
  tag: K,
  text?: string,
  className?: string,
): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function renderOps(
  target: HTMLElement,
  runs: RunsResponse,
  deliveries: DeliveryItem[],
  doc: Document,
  onRetry: () => void,
): void {
  const parts: HTMLElement[] = [];
  const last = runs.runs[0];
  parts.push(
    el(
      doc,
      "p",
      last
        ? `Última rodada${last.dry_run ? " (teste)" : ""}: ${runSummary(last.stats)}`
        : "Nenhuma rodada registrada ainda.",
      "ops-note",
    ),
  );
  if (runs.sources.length) {
    const table = el(doc, "table", undefined, "ops-table");
    const head = el(doc, "tr");
    for (const label of ["Fonte", "Últimas rodadas", "Itens na última"]) {
      head.append(el(doc, "th", label));
    }
    table.append(el(doc, "thead"));
    table.tHead?.append(head);
    const body = el(doc, "tbody");
    for (const source of runs.sources) {
      const row = el(doc, "tr");
      const name = el(doc, "td");
      const state = source.consecutive_failures ? "err" : "ok";
      name.append(el(doc, "span", "", `dot-state ${state}`), doc.createTextNode(source.source));
      const spark = el(doc, "td");
      const bars = el(doc, "span", undefined, "spark");
      bars.setAttribute("role", "img");
      const failed = source.history.filter((h) => !h.ok).length;
      bars.setAttribute(
        "aria-label",
        `${source.history.length - failed} de ${source.history.length} rodadas sem erro` +
          (source.consecutive_failures
            ? `; falhando há ${source.consecutive_failures} seguidas`
            : ""),
      );
      for (const entry of source.history) bars.append(el(doc, "i", "", entry.ok ? "" : "x"));
      spark.append(bars);
      row.append(name, spark, el(doc, "td", String(source.last_found)));
      body.append(row);
    }
    table.append(body);
    parts.push(table);
  }
  const queue = el(doc, "div", undefined, "ops-queue");
  queue.append(el(doc, "h3", `Fila de entrega (${deliveries.length})`));
  if (deliveries.length) {
    const list = el(doc, "ul");
    for (const item of deliveries) {
      list.append(
        el(
          doc,
          "li",
          `${item.title} · ${item.attempts} tentativa${item.attempts === 1 ? "" : "s"} · ${item.error}`,
        ),
      );
    }
    const retry = el(doc, "button", "Reenviar agora", "refresh-button");
    retry.type = "button";
    retry.addEventListener("click", onRetry);
    queue.append(list, retry);
  } else {
    queue.append(el(doc, "p", "Nada esperando: todo anúncio aprovado chegou ao Telegram.", "ops-note"));
  }
  parts.push(queue);
  target.replaceChildren(...parts);
}

async function loadOps(target: HTMLElement, fetchImpl: FetchLike, doc: Document): Promise<void> {
  target.replaceChildren(el(doc, "p", "Carregando status…", "ops-note"));
  try {
    const [runsResponse, deliveriesResponse] = await Promise.all([
      fetchImpl("/api/runs"),
      fetchImpl("/api/deliveries"),
    ]);
    if ([runsResponse.status, deliveriesResponse.status].some((s) => s === 401 || s === 403)) {
      target.replaceChildren(
        el(
          doc,
          "p",
          "O status fica disponível no painel local ou no app desktop com o token do radar.",
          "ops-note",
        ),
      );
      return;
    }
    if (!runsResponse.ok || !deliveriesResponse.ok) throw new Error("Falha na API");
    const runs = (await runsResponse.json()) as RunsResponse;
    const deliveries = ((await deliveriesResponse.json()) as { items: DeliveryItem[] }).items;
    renderOps(target, runs, deliveries, doc, () => {
      void (async () => {
        const response = await fetchImpl("/api/deliveries/retry", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        if (!response.ok) {
          const data = (await response.json().catch(() => ({}))) as { error?: string };
          target.append(el(doc, "p", data.error ?? "Não foi possível reenviar.", "ops-note"));
          return;
        }
        await loadOps(target, fetchImpl, doc);
      })();
    });
  } catch {
    target.replaceChildren(el(doc, "p", "Não foi possível carregar o status.", "ops-note"));
  }
}

if (typeof document !== "undefined" && document.querySelector("#cards") !== null) {
  void createApp(document).loadItems();
}
