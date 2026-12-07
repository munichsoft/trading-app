import type {
  ChatMessage,
  DeepDebateData,
  DisplayCurrency,
  FxRateResponse,
  HealthStatus,
  ManualScalableStartResponse,
  NewsArticleItem,
  PortfolioHolding,
  PortfolioSummaryData,
  Result,
  ScalableStatus,
  SecFilingItem,
  SecFilingsData,
  StockMetrics,
  StockSearchItem,
  StreamEvent,
  TrendCode,
  WatchlistAddResult,
  WatchlistEvalItem,
  WatchlistImportResult,
  WatchlistSidebarItem,
  WidgetPayload,
} from "./types";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(obj: Record<string, unknown>, key: string, fallback = ""): string {
  const val = obj[key];
  return typeof val === "string" ? val : fallback;
}

function readNullableString(obj: Record<string, unknown>, key: string): string | null {
  const val = obj[key];
  return typeof val === "string" ? val : null;
}

function readNumber(obj: Record<string, unknown>, key: string, fallback = 0): number {
  const val = obj[key];
  return typeof val === "number" && Number.isFinite(val) ? val : fallback;
}

function readNullableNumber(obj: Record<string, unknown>, key: string): number | null {
  const val = obj[key];
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

function parseTrendCode(raw: unknown): TrendCode {
  switch (raw) {
    case "strong_bullish":
    case "bullish":
    case "testing_200_sma":
    case "below_200_sma":
    case "insufficient_history":
      return raw;
    default:
      return "insufficient_history";
  }
}

function parseStockMetrics(raw: unknown): StockMetrics | null {
  if (!isRecord(raw)) {
    return null;
  }
  const ticker = readString(raw, "ticker");
  if (!ticker) {
    return null;
  }
  return {
    ticker,
    name: readString(raw, "name", ticker),
    currency: readString(raw, "currency", "USD"),
    price: readNumber(raw, "price"),
    pe_forward: readNullableNumber(raw, "pe_forward"),
    pe_trailing: readNullableNumber(raw, "pe_trailing"),
    peg: readNullableNumber(raw, "peg"),
    target_mean: readNullableNumber(raw, "target_mean"),
    target_high: readNullableNumber(raw, "target_high"),
    target_low: readNullableNumber(raw, "target_low"),
    recommendation: readString(raw, "recommendation", "N/A"),
    next_earnings_date: readNullableString(raw, "next_earnings_date"),
    rsi_14: readNullableNumber(raw, "rsi_14"),
    sma_50: readNullableNumber(raw, "sma_50"),
    sma_200: readNullableNumber(raw, "sma_200"),
    high_52w: readNullableNumber(raw, "high_52w"),
    low_52w: readNullableNumber(raw, "low_52w"),
    trend: readString(raw, "trend", "Unknown"),
    trend_code: parseTrendCode(raw["trend_code"]),
  };
}

function parseSecFilingsData(raw: unknown): SecFilingsData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const rawFilings = raw["filings"];
  const filings: SecFilingItem[] = [];
  if (Array.isArray(rawFilings)) {
    for (const entry of rawFilings) {
      if (isRecord(entry)) {
        filings.push({
          form: readString(entry, "form"),
          filing_date: readString(entry, "filing_date"),
          accession_number: readString(entry, "accession_number"),
          document_url: readString(entry, "document_url"),
          excerpt: readString(entry, "excerpt"),
        });
      }
    }
  }
  return {
    ticker: readString(raw, "ticker"),
    cik: readString(raw, "cik"),
    entity_name: readString(raw, "entity_name"),
    filings,
  };
}

function parseWatchlistItem(raw: unknown): WatchlistEvalItem | null {
  if (!isRecord(raw)) {
    return null;
  }
  const ticker = readString(raw, "ticker");
  if (!ticker) {
    return null;
  }
  return {
    ticker,
    name: readString(raw, "name", ticker),
    price_usd: readNumber(raw, "price_usd"),
    price_eur: readNumber(raw, "price_eur"),
    entry_low_usd: readNumber(raw, "entry_low_usd"),
    entry_high_usd: readNumber(raw, "entry_high_usd"),
    stop_loss_usd: readNullableNumber(raw, "stop_loss_usd"),
    take_profit_usd: readNullableNumber(raw, "take_profit_usd"),
    status: readString(raw, "status"),
    distance_pct: readNumber(raw, "distance_pct"),
    notes: readString(raw, "notes"),
  };
}

function parseDeepDebate(raw: unknown): DeepDebateData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const ticker = readString(raw, "ticker");
  if (!ticker) {
    return null;
  }
  return {
    ticker,
    signal: readString(raw, "signal", "REVIEW"),
    trade_date: readString(raw, "trade_date"),
    market_report: readString(raw, "market_report"),
    sentiment_report: readString(raw, "sentiment_report"),
    news_report: readString(raw, "news_report"),
    fundamentals_report: readString(raw, "fundamentals_report"),
    investment_plan: readString(raw, "investment_plan"),
    final_trade_decision: readString(raw, "final_trade_decision"),
  };
}

function parsePortfolioSummary(raw: unknown): PortfolioSummaryData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const rawHoldings = raw["holdings"];
  const holdings: PortfolioHolding[] = [];
  if (Array.isArray(rawHoldings)) {
    for (const h of rawHoldings) {
      if (isRecord(h)) {
        holdings.push({
          name: readString(h, "name", "Unknown"),
          isin: readString(h, "isin"),
          quantity: readNumber(h, "quantity"),
          fifo_price: readNumber(h, "fifo_price"),
          current_quote: readNumber(h, "current_quote"),
          valuation: readNumber(h, "valuation"),
          unrealized_pnl: readNumber(h, "unrealized_pnl"),
          return_pct: readNumber(h, "return_pct"),
          target_5pct_price: readNumber(h, "target_5pct_price"),
          reached_5pct: h["reached_5pct"] === true,
        });
      }
    }
  }
  return {
    currency: readString(raw, "currency", "EUR"),
    total_valuation: readNumber(raw, "total_valuation"),
    securities_valuation: readNumber(raw, "securities_valuation"),
    crypto_valuation: readNumber(raw, "crypto_valuation"),
    cash_balance: readNumber(raw, "cash_balance"),
    buying_power: readNumber(raw, "buying_power"),
    holdings,
  };
}

function parseWidgetPayload(raw: unknown): WidgetPayload | null {
  if (!isRecord(raw)) {
    return null;
  }
  const kind = readString(raw, "kind");
  if (kind === "stock_metrics") {
    const metrics = parseStockMetrics(raw["metrics"]);
    return metrics ? { kind, metrics } : null;
  }
  if (kind === "comparison_table") {
    const rawItems = raw["items"];
    if (!Array.isArray(rawItems)) {
      return null;
    }
    const items = rawItems
      .map((item) => parseStockMetrics(item))
      .filter((item): item is StockMetrics => item !== null);
    return { kind, items };
  }
  if (kind === "sec_filings") {
    const data = parseSecFilingsData(raw["data"]);
    return data ? { kind, data } : null;
  }
  if (kind === "watchlist_table") {
    const rawItems = raw["items"];
    if (!Array.isArray(rawItems)) {
      return null;
    }
    const items = rawItems
      .map((item) => parseWatchlistItem(item))
      .filter((item): item is WatchlistEvalItem => item !== null);
    return { kind, items };
  }
  if (kind === "deep_debate") {
    const debate = parseDeepDebate(raw["debate"]);
    return debate ? { kind, debate } : null;
  }
  if (kind === "portfolio_summary") {
    const summary = parsePortfolioSummary(raw["summary"]);
    return summary ? { kind, summary } : null;
  }
  if (kind === "broker_data") {
    const data = raw["data"];
    return {
      kind,
      tool: readString(raw, "tool", "broker"),
      data: isRecord(data) ? data : { result: data },
    };
  }
  return null;
}

export function parseStreamEvent(raw: unknown): StreamEvent | null {
  if (!isRecord(raw)) {
    return null;
  }
  const type = readString(raw, "type");
  switch (type) {
    case "status": {
      const stage = readNullableString(raw, "stage");
      return stage
        ? { type, message: readString(raw, "message"), stage }
        : { type, message: readString(raw, "message") };
    }
    case "tool_start": {
      const source = raw["source"] === "scalable_mcp" ? "scalable_mcp" : "research";
      return { type, tool: readString(raw, "tool"), source };
    }
    case "tool_result": {
      const errMsg = readNullableString(raw, "error");
      return errMsg
        ? { type, tool: readString(raw, "tool"), ok: raw["ok"] === true, error: errMsg }
        : { type, tool: readString(raw, "tool"), ok: raw["ok"] === true };
    }
    case "widget": {
      const widget = parseWidgetPayload(raw["widget"]);
      return widget ? { type, widget } : null;
    }
    case "token":
      return { type, text: readString(raw, "text") };
    case "done":
      return { type };
    case "error":
      return {
        type,
        code: readString(raw, "code", "unknown"),
        message: readString(raw, "message", "Unexpected error"),
      };
    default:
      return null;
  }
}

export function parseSseLines(rawChunk: string): StreamEvent[] {
  const events: StreamEvent[] = [];
  const lines = rawChunk.split(/\r?\n/);
  for (const line of lines) {
    if (!line.startsWith("data: ")) {
      continue;
    }
    const jsonPayload = line.slice(6).trim();
    if (!jsonPayload) {
      continue;
    }
    try {
      const parsed: unknown = JSON.parse(jsonPayload);
      const ev = parseStreamEvent(parsed);
      if (ev !== null) {
        events.push(ev);
      }
    } catch {
      // Ignore malformed SSE chunks without crashing stream reader
    }
  }
  return events;
}

export interface StreamChatTurnParams {
  messages: ChatMessage[];
  deepDebate: boolean;
  preferredCurrency?: DisplayCurrency;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
}

export async function* streamChatTurn(
  params: StreamChatTurnParams,
): AsyncGenerator<StreamEvent, void, undefined> {
  const doFetch = params.fetchImpl ?? fetch;
  let response: Response;
  try {
    response = await doFetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: params.messages,
        deep_debate: params.deepDebate,
        preferred_currency: params.preferredCurrency ?? "USD",
      }),
      signal: params.signal,
    });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "Network error";
    yield { type: "error", code: "network_error", message: msg };
    return;
  }

  if (!response.ok) {
    const errBody = await response.text().catch(() => "");
    yield {
      type: "error",
      code: `http_${response.status}`,
      message: `Request failed (HTTP ${response.status})${errBody ? `: ${errBody}` : ""}`,
    };
    return;
  }

  if (!response.body) {
    yield { type: "error", code: "empty_stream", message: "Response stream unavailable" };
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const lastBoundary = buffer.lastIndexOf("\n\n");
      if (lastBoundary === -1) {
        continue;
      }
      const completePart = buffer.slice(0, lastBoundary + 2);
      buffer = buffer.slice(lastBoundary + 2);
      for (const ev of parseSseLines(completePart)) {
        yield ev;
      }
    }
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      yield { type: "error", code: "aborted", message: "Generation stopped by user." };
      return;
    }
    const msg = err instanceof Error ? err.message : "Stream read failed";
    yield { type: "error", code: "stream_error", message: msg };
    return;
  }

  if (buffer.trim()) {
    for (const ev of parseSseLines(buffer)) {
      yield ev;
    }
  }
}

async function readHttpError(res: Response): Promise<string> {
  try {
    const raw: unknown = await res.json();
    if (isRecord(raw)) {
      const detail = readString(raw, "detail");
      if (detail) {
        return detail;
      }
    }
  } catch {
    // Fall back to status code when error body is absent or non-JSON.
  }
  return `HTTP ${res.status}`;
}

function parseScalableStatus(raw: Record<string, unknown>, strict = false): ScalableStatus | null {
  if (strict && typeof raw["connected"] !== "boolean") {
    return null;
  }
  return {
    connected: raw["connected"] === true,
    expires_at: readNullableNumber(raw, "expires_at"),
  };
}

async function requestJson<T>(
  url: string,
  init: RequestInit,
  parser: (raw: Record<string, unknown>) => T | null,
  fetchImpl: typeof fetch = fetch,
): Promise<Result<T>> {
  try {
    const res = await fetchImpl(url, init);
    if (!res.ok) {
      return { ok: false, error: await readHttpError(res) };
    }
    const raw: unknown = await res.json();
    if (!isRecord(raw)) {
      return { ok: false, error: "Invalid JSON payload" };
    }
    const parsed = parser(raw);
    return parsed !== null ? { ok: true, data: parsed } : { ok: false, error: "Unexpected response shape" };
  } catch (err: unknown) {
    return { ok: false, error: err instanceof Error ? err.message : "Request failed" };
  }
}

export async function fetchScalableStatus(): Promise<Result<ScalableStatus>> {
  return requestJson("/api/auth/scalable/status", { cache: "no-store" }, (raw) =>
    parseScalableStatus(raw),
  );
}

export async function fetchHealthStatus(): Promise<Result<HealthStatus>> {
  return requestJson("/api/health", { cache: "no-store" }, (raw) => ({
    ok: raw["ok"] === true,
    gemini_configured: raw["gemini_configured"] === true,
    gemini_model: readString(raw, "gemini_model", "gemini-3.5-flash-lite"),
    scalable_mcp_url: readString(raw, "scalable_mcp_url"),
  }));
}

export async function fetchPortfolioSummary(): Promise<Result<PortfolioSummaryData>> {
  return requestJson("/api/portfolio", { cache: "no-store" }, (raw) => parsePortfolioSummary(raw));
}

export async function logoutScalable(fetchImpl?: typeof fetch): Promise<Result<boolean>> {
  return requestJson(
    "/api/auth/scalable/logout",
    { method: "POST" },
    (raw) => (raw["ok"] === true ? true : null),
    fetchImpl,
  );
}

function parseWatchlistSidebarItem(raw: unknown): WatchlistSidebarItem | null {
  if (!isRecord(raw)) {
    return null;
  }
  const ticker = readString(raw, "ticker");
  if (!ticker) {
    return null;
  }
  return {
    ticker,
    name: readString(raw, "name", ticker),
    exchange: readString(raw, "exchange"),
    isin: readString(raw, "isin"),
    currency: readString(raw, "currency", "USD"),
    price: readNullableNumber(raw, "price"),
    change_pct: readNullableNumber(raw, "change_pct"),
  };
}

function parseWatchlistSidebarList(rawItems: unknown): WatchlistSidebarItem[] {
  if (!Array.isArray(rawItems)) {
    return [];
  }
  const items: WatchlistSidebarItem[] = [];
  for (const entry of rawItems) {
    const parsed = parseWatchlistSidebarItem(entry);
    if (parsed !== null) {
      items.push(parsed);
    }
  }
  return items;
}

export async function searchStocks(
  query: string,
  fetchImpl?: typeof fetch,
): Promise<Result<StockSearchItem[]>> {
  const clean = query.trim();
  if (!clean) {
    return { ok: true, data: [] };
  }
  return requestJson(
    `/api/stocks/search?q=${encodeURIComponent(clean)}`,
    { cache: "no-store" },
    (raw) => {
      const rawItems = raw["items"];
      if (!Array.isArray(rawItems)) {
        return null;
      }
      const items: StockSearchItem[] = [];
      for (const entry of rawItems) {
        if (!isRecord(entry)) {
          continue;
        }
        const symbol = readString(entry, "symbol");
        if (!symbol) {
          continue;
        }
        items.push({
          symbol,
          name: readString(entry, "name", symbol),
          exchange: readString(entry, "exchange"),
          quote_type: readString(entry, "quote_type", "EQUITY"),
          sector: readString(entry, "sector"),
        });
      }
      return items;
    },
    fetchImpl,
  );
}

export async function fetchWatchlist(
  fetchImpl?: typeof fetch,
): Promise<Result<WatchlistSidebarItem[]>> {
  return requestJson(
    "/api/watchlist",
    { cache: "no-store" },
    (raw) => (Array.isArray(raw["items"]) ? parseWatchlistSidebarList(raw["items"]) : null),
    fetchImpl,
  );
}

export async function addWatchlistTicker(
  params: { ticker: string; name?: string; exchange?: string; isin?: string },
  fetchImpl?: typeof fetch,
): Promise<Result<WatchlistAddResult>> {
  return requestJson(
    "/api/watchlist",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ticker: params.ticker,
        name: params.name ?? "",
        exchange: params.exchange ?? "",
        isin: params.isin ?? "",
      }),
    },
    (raw) => {
      const item = parseWatchlistSidebarItem(raw["item"]);
      if (!item) {
        return null;
      }
      return {
        item,
        scalable_synced: raw["scalable_synced"] === true,
      };
    },
    fetchImpl,
  );
}

export async function removeWatchlistTicker(
  ticker: string,
  fetchImpl?: typeof fetch,
): Promise<Result<{ ok: boolean; ticker: string }>> {
  return requestJson(
    `/api/watchlist/${encodeURIComponent(ticker.toUpperCase().trim())}`,
    { method: "DELETE" },
    (raw) => ({
      ok: raw["ok"] === true,
      ticker: readString(raw, "ticker", ticker.toUpperCase().trim()),
    }),
    fetchImpl,
  );
}

export async function importScalableHoldingsToWatchlist(
  fetchImpl?: typeof fetch,
): Promise<Result<WatchlistImportResult>> {
  return requestJson(
    "/api/watchlist/import-scalable",
    { method: "POST" },
    (raw) => {
      if (!Array.isArray(raw["items"])) {
        return null;
      }
      return {
        items: parseWatchlistSidebarList(raw["items"]),
        imported_count: readNumber(raw, "imported_count"),
      };
    },
    fetchImpl,
  );
}

export async function fetchWatchlistNews(
  tickers?: readonly string[],
  fetchImpl?: typeof fetch,
): Promise<Result<NewsArticleItem[]>> {
  const clean = (tickers ?? []).map((t) => t.trim().toUpperCase()).filter(Boolean);
  const query = clean.length > 0 ? `?tickers=${encodeURIComponent(clean.join(","))}` : "";
  return requestJson(
    `/api/news${query}`,
    { cache: "no-store" },
    (raw) => {
      const rawItems = raw["items"];
      if (!Array.isArray(rawItems)) {
        return null;
      }
      const items: NewsArticleItem[] = [];
      for (const entry of rawItems) {
        if (!isRecord(entry)) {
          continue;
        }
        const title = readString(entry, "title");
        if (!title) {
          continue;
        }
        const rawTickers = entry["tickers"];
        const tickerList: string[] = [];
        if (Array.isArray(rawTickers)) {
          for (const tk of rawTickers) {
            if (typeof tk === "string" && tk.trim()) {
              tickerList.push(tk.trim().toUpperCase());
            }
          }
        }
        items.push({
          id: readString(entry, "id", title),
          tickers: tickerList,
          title,
          summary: readString(entry, "summary"),
          publisher: readString(entry, "publisher", "Market Feed"),
          published_at: readString(entry, "published_at"),
          url: readString(entry, "url"),
          importance: entry["importance"] === "important" ? "important" : "general",
          category_tag: readString(entry, "category_tag", "Market News"),
        });
      }
      return items;
    },
    fetchImpl,
  );
}

export async function fetchFxRate(
  fetchImpl?: typeof fetch,
): Promise<Result<FxRateResponse>> {
  return requestJson(
    "/api/fx-rate",
    { cache: "no-store" },
    (raw) => {
      const rate = raw["eur_usd"];
      if (typeof rate !== "number" || !Number.isFinite(rate) || rate <= 0) {
        return null;
      }
      const rawRates = raw["rates_per_eur"];
      const ratesPerEur: Record<string, number> = {};
      if (isRecord(rawRates)) {
        for (const [k, v] of Object.entries(rawRates)) {
          if (typeof v === "number" && Number.isFinite(v) && v > 0) {
            ratesPerEur[k.toUpperCase()] = v;
          }
        }
      }
      return {
        eur_usd: rate,
        ...(Object.keys(ratesPerEur).length > 0 ? { rates_per_eur: ratesPerEur } : {}),
      };
    },
    fetchImpl,
  );
}

export async function startManualScalableAuth(
  fetchImpl?: typeof fetch,
): Promise<Result<ManualScalableStartResponse>> {
  return requestJson(
    "/api/auth/scalable/manual/start",
    { method: "POST" },
    (raw) => {
      const authorizeUrl = readString(raw, "authorize_url");
      const redirectUri = readString(raw, "redirect_uri");
      if (!authorizeUrl || !redirectUri) {
        return null;
      }
      return { authorize_url: authorizeUrl, redirect_uri: redirectUri };
    },
    fetchImpl,
  );
}

export async function completeManualScalableAuth(
  callbackUrl: string,
  fetchImpl?: typeof fetch,
): Promise<Result<ScalableStatus>> {
  return requestJson(
    "/api/auth/scalable/manual/complete",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ callback_url: callbackUrl.trim() }),
    },
    (raw) => parseScalableStatus(raw, true),
    fetchImpl,
  );
}


