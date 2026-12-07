export type Result<T, E = string> =
  | { ok: true; data: T }
  | { ok: false; error: E };

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export type TrendCode =
  | "strong_bullish"
  | "bullish"
  | "testing_200_sma"
  | "below_200_sma"
  | "insufficient_history";

export interface StockMetrics {
  ticker: string;
  name: string;
  currency: string;
  price: number;
  pe_forward: number | null;
  pe_trailing: number | null;
  peg: number | null;
  target_mean: number | null;
  target_high: number | null;
  target_low: number | null;
  recommendation: string;
  next_earnings_date: string | null;
  rsi_14: number | null;
  sma_50: number | null;
  sma_200: number | null;
  high_52w: number | null;
  low_52w: number | null;
  trend: string;
  trend_code: TrendCode;
}

export interface SecFilingItem {
  form: string;
  filing_date: string;
  accession_number: string;
  document_url: string;
  excerpt: string;
}

export interface SecFilingsData {
  ticker: string;
  cik: string;
  entity_name: string;
  filings: SecFilingItem[];
}

export interface WatchlistEvalItem {
  ticker: string;
  name: string;
  price_usd: number;
  price_eur: number;
  entry_low_usd: number;
  entry_high_usd: number;
  stop_loss_usd: number | null;
  take_profit_usd: number | null;
  status: string;
  distance_pct: number;
  notes: string;
}

export interface DeepDebateData {
  ticker: string;
  signal: string;
  trade_date: string;
  market_report: string;
  sentiment_report: string;
  news_report: string;
  fundamentals_report: string;
  investment_plan: string;
  final_trade_decision: string;
}

export interface PortfolioHolding {
  name: string;
  isin: string;
  quantity: number;
  fifo_price: number;
  current_quote: number;
  valuation: number;
  unrealized_pnl: number;
  return_pct: number;
  target_5pct_price: number;
  reached_5pct: boolean;
}

export interface PortfolioSummaryData {
  currency: string;
  total_valuation: number;
  securities_valuation: number;
  crypto_valuation: number;
  cash_balance: number;
  buying_power: number;
  holdings: PortfolioHolding[];
}

export type WidgetPayload =
  | { kind: "stock_metrics"; metrics: StockMetrics }
  | { kind: "comparison_table"; items: StockMetrics[] }
  | { kind: "sec_filings"; data: SecFilingsData }
  | { kind: "watchlist_table"; items: WatchlistEvalItem[] }
  | { kind: "deep_debate"; debate: DeepDebateData }
  | { kind: "portfolio_summary"; summary: PortfolioSummaryData }
  | { kind: "broker_data"; tool: string; data: Record<string, unknown> };

export type StreamEvent =
  | { type: "status"; message: string; stage?: string }
  | { type: "tool_start"; tool: string; source: "research" | "scalable_mcp" }
  | { type: "tool_result"; tool: string; ok: boolean; error?: string }
  | { type: "widget"; widget: WidgetPayload }
  | { type: "token"; text: string }
  | { type: "done" }
  | { type: "error"; code: string; message: string };

export interface ScalableStatus {
  connected: boolean;
  expires_at: number | null;
}

export interface HealthStatus {
  ok: boolean;
  gemini_configured: boolean;
  gemini_model: string;
  scalable_mcp_url: string;
}

export interface StockSearchItem {
  symbol: string;
  name: string;
  exchange: string;
  quote_type: string;
  sector: string;
}

export interface WatchlistSidebarItem {
  ticker: string;
  name: string;
  exchange: string;
  isin: string;
  currency: string;
  price: number | null;
  change_pct: number | null;
}

export interface WatchlistAddResult {
  item: WatchlistSidebarItem;
  scalable_synced: boolean;
}

export interface WatchlistImportResult {
  items: WatchlistSidebarItem[];
  imported_count: number;
}

export type NewsImportance = "important" | "general";

export interface NewsArticleItem {
  id: string;
  tickers: string[];
  title: string;
  summary: string;
  publisher: string;
  published_at: string;
  url: string;
  importance: NewsImportance;
  category_tag: string;
}

export type DisplayCurrency = "USD" | "EUR";

export interface FxRateResponse {
  eur_usd: number;
  rates_per_eur?: Record<string, number>;
}

export interface ManualScalableStartResponse {
  authorize_url: string;
  redirect_uri: string;
}

