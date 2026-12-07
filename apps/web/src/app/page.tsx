"use client";

import type { FormEvent, ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  Bookmark,
  Bot,
  Briefcase,
  Check,
  ChevronDown,
  Copy,
  Link2,
  LogOut,
  MessageSquare,
  Newspaper,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  Square,
  Terminal,
  User,
} from "lucide-react";

import { ManualScalableModal } from "@/components/ManualScalableModal";
import { MarkdownContent } from "@/components/MarkdownContent";
import { StockSearchBar } from "@/components/StockSearchBar";
import { WatchlistNewsPanel } from "@/components/WatchlistNewsPanel";
import { WatchlistSidebar } from "@/components/WatchlistSidebar";
import { WidgetRenderer } from "@/components/WidgetRenderer";
import {
  addWatchlistTicker,
  fetchFxRate,
  fetchHealthStatus,
  fetchPortfolioSummary,
  fetchScalableStatus,
  fetchWatchlist,
  fetchWatchlistNews,
  importScalableHoldingsToWatchlist,
  logoutScalable,
  removeWatchlistTicker,
  streamChatTurn,
} from "@/lib/chatClient";
import { DEFAULT_EUR_USD_RATE } from "@/lib/formatters";
import { isTickerWatched } from "@/lib/newsHelpers";
import type {
  ChatMessage,
  DisplayCurrency,
  HealthStatus,
  NewsArticleItem,
  ScalableStatus,
  StockSearchItem,
  WatchlistSidebarItem,
  WidgetPayload,
} from "@/lib/types";
import {
  formatActivitySummaryText,
  markAllToolsStopped,
  markToolResultDone,
  partitionMessageWidgets,
  summarizeToolActivity,
  type ToolActivityItem,
} from "@/lib/widgetHelpers";

function ToolPillList({
  tools,
  keyPrefix,
  showErrors = false,
}: {
  tools: readonly ToolActivityItem[];
  keyPrefix: string;
  showErrors?: boolean;
}): ReactNode {
  const failedWithMsg = showErrors ? tools.filter((t) => t.done && t.ok === false && t.error) : [];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {tools.map((t, idx) => (
          <span
            key={`${keyPrefix}-${t.name}-${idx}`}
            title={t.error}
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
              t.done
                ? t.ok
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                : "animate-pulse border-sky-500/30 bg-sky-500/10 text-sky-200"
            }`}
          >
            {t.source === "scalable_mcp" ? "MCP: " : ""}
            {t.name}
          </span>
        ))}
      </div>
      {failedWithMsg.length > 0 ? (
        <ul className="space-y-1 rounded-lg border border-rose-500/20 bg-rose-500/5 px-2.5 py-2 text-[11px] text-rose-200">
          {failedWithMsg.map((t, idx) => (
            <li key={`${keyPrefix}-err-${t.name}-${idx}`}>
              <span className="font-semibold">{t.name}:</span> {t.error}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

interface UiMessage extends ChatMessage {
  id: string;
  widgets: WidgetPayload[];
  tools: ToolActivityItem[];
  stages: string[];
  statusText?: string;
}

interface PromptChip {
  label: string;
  prompt: string;
  requiresScalable: boolean;
  deepDebate: boolean;
}

const PROMPT_CHIPS: PromptChip[] = [
  {
    label: "Compare NVDA vs AVGO vs AMD",
    prompt: "Compare NVDA vs AVGO vs AMD on Forward P/E, PEG, RSI-14, 50/200 SMA, and analyst targets.",
    requiresScalable: false,
    deepDebate: false,
  },
  {
    label: "GOOGL Snapshot & Earnings",
    prompt: "Show quick valuation metrics, RSI-14, 50/200-day SMA, and next earnings date for GOOGL.",
    requiresScalable: false,
    deepDebate: false,
  },
  {
    label: "META SEC 10-K / 10-Q Filings",
    prompt: "Look up recent SEC EDGAR 10-K, 10-Q, and 8-K filings with excerpts for META.",
    requiresScalable: false,
    deepDebate: false,
  },
  {
    label: "Scan Watchlist Entry Zones",
    prompt:
      "Evaluate these watchlist setups against live USD and EUR prices: NVDA entry 120-135, AVGO entry 180-200, GOOGL entry 170-185.",
    requiresScalable: false,
    deepDebate: false,
  },
  {
    label: "My Scalable Holdings & +5% Targets",
    prompt: "Show my Scalable Capital portfolio overview, cash balance, holdings, and +5% take-profit targets.",
    requiresScalable: true,
    deepDebate: false,
  },
  {
    label: "Deep Debate: AVGO (12-Agent)",
    prompt: "Run a full TradingAgents Bull vs. Bear multi-agent debate audit on AVGO.",
    requiresScalable: false,
    deepDebate: true,
  },
];

export default function TradingGptPage(): ReactNode {
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState<string>("");
  const [deepDebate, setDeepDebate] = useState<boolean>(false);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [authStatus, setAuthStatus] = useState<ScalableStatus>({
    connected: false,
    expires_at: null,
  });
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistSidebarItem[]>([]);
  const [watchlistLoading, setWatchlistLoading] = useState<boolean>(true);
  const [busyWatchTicker, setBusyWatchTicker] = useState<string | null>(null);
  const [importingHoldings, setImportingHoldings] = useState<boolean>(false);
  const [selectedNewsTicker, setSelectedNewsTicker] = useState<string | null>(null);
  const [newsArticles, setNewsArticles] = useState<NewsArticleItem[]>([]);
  const [newsLoading, setNewsLoading] = useState<boolean>(false);
  const [mobilePanel, setMobilePanel] = useState<"chat" | "watchlist" | "news">("chat");
  const [displayCurrency, setDisplayCurrency] = useState<DisplayCurrency>("USD");
  const [needsCurrencyChoice, setNeedsCurrencyChoice] = useState<boolean>(false);
  const [eurUsdRate, setEurUsdRate] = useState<number>(DEFAULT_EUR_USD_RATE);
  const [ratesPerEur, setRatesPerEur] = useState<Readonly<Record<string, number>> | undefined>(
    undefined,
  );
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const [manualConnectOpen, setManualConnectOpen] = useState<boolean>(false);

  function handleSelectCurrency(next: DisplayCurrency): void {
    setDisplayCurrency(next);
    setNeedsCurrencyChoice(false);
    try {
      window.localStorage.setItem("trading_gpt_currency", next);
    } catch {
      // localStorage unavailable
    }
  }

  async function refreshNewsForTickers(tickers: readonly string[]): Promise<void> {
    if (tickers.length === 0) {
      setNewsArticles([]);
      return;
    }
    setNewsLoading(true);
    try {
      const res = await fetchWatchlistNews(tickers);
      if (res.ok) {
        setNewsArticles(res.data);
      } else {
        setBannerError(`Failed to load watchlist news: ${res.error}`);
      }
    } finally {
      setNewsLoading(false);
    }
  }

  async function refreshWatchlistAndNews(): Promise<void> {
    setWatchlistLoading(true);
    try {
      const res = await fetchWatchlist();
      if (res.ok) {
        setWatchlist(res.data);
        await refreshNewsForTickers(res.data.map((i) => i.ticker));
      } else {
        setBannerError(`Failed to load watchlist: ${res.error}`);
      }
    } finally {
      setWatchlistLoading(false);
    }
  }

  useEffect(() => {
    try {
      const savedCurrency = window.localStorage.getItem("trading_gpt_currency");
      if (savedCurrency === "USD" || savedCurrency === "EUR") {
        setDisplayCurrency(savedCurrency);
      } else {
        setNeedsCurrencyChoice(true);
      }
    } catch {
      setNeedsCurrencyChoice(true);
    }

    const params = new URLSearchParams(window.location.search);
    const authErr = params.get("auth_error");
    const manualConnect = params.get("manual_connect") === "1";
    const isAllowlistAuthError =
      Boolean(authErr) && authErr?.toLowerCase().includes("allowlist") === true;
    if (manualConnect || isAllowlistAuthError) {
      setManualConnectOpen(true);
    } else if (authErr) {
      setBannerError(`Scalable Capital connection failed: ${authErr}`);
    }
    if (params.has("connected") || params.has("auth_error") || params.has("manual_connect")) {
      window.history.replaceState({}, "", "/");
    }

    void fetchScalableStatus().then((res) => {
      if (res.ok) {
        setAuthStatus(res.data);
      }
    });
    void fetchHealthStatus().then((res) => {
      if (res.ok) {
        setHealth(res.data);
      }
    });
    void fetchFxRate().then((res) => {
      if (res.ok) {
        setEurUsdRate(res.data.eur_usd);
        if (res.data.rates_per_eur) {
          setRatesPerEur(res.data.rates_per_eur);
        }
      }
    });
    void refreshWatchlistAndNews();
    // Initial mount load only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleToggleSearchWatchlist(item: StockSearchItem): Promise<void> {
    setBannerError(null);
    if (isTickerWatched(watchlist, item.symbol)) {
      await handleRemoveWatchlistTicker(item.symbol);
      return;
    }
    const res = await addWatchlistTicker({
      ticker: item.symbol,
      name: item.name,
      exchange: item.exchange,
    });
    if (!res.ok) {
      setBannerError(`Could not add ${item.symbol}: ${res.error}`);
      return;
    }
    const nextList = [...watchlist.filter((w) => w.ticker !== res.data.item.ticker), res.data.item];
    setWatchlist(nextList);
    await refreshNewsForTickers(nextList.map((i) => i.ticker));
  }

  async function handleRemoveWatchlistTicker(ticker: string): Promise<void> {
    setBusyWatchTicker(ticker);
    try {
      const res = await removeWatchlistTicker(ticker);
      if (!res.ok) {
        setBannerError(`Could not remove ${ticker}: ${res.error}`);
        return;
      }
      const nextList = watchlist.filter((w) => w.ticker.toUpperCase() !== ticker.toUpperCase());
      setWatchlist(nextList);
      if (selectedNewsTicker?.toUpperCase() === ticker.toUpperCase()) {
        setSelectedNewsTicker(null);
      }
      await refreshNewsForTickers(nextList.map((i) => i.ticker));
    } finally {
      setBusyWatchTicker((cur) => (cur === ticker ? null : cur));
    }
  }

  async function handleImportScalableHoldings(): Promise<void> {
    setBannerError(null);
    setImportingHoldings(true);
    try {
      const res = await importScalableHoldingsToWatchlist();
      if (!res.ok) {
        setBannerError(`Holdings import failed: ${res.error}`);
        return;
      }
      setWatchlist(res.data.items);
      await refreshNewsForTickers(res.data.items.map((i) => i.ticker));
    } finally {
      setImportingHoldings(false);
    }
  }

  function handleAnalyzeStock(symbol: string, name: string): void {
    setMobilePanel("chat");
    void sendPrompt(
      `Analyze ${name} (${symbol}) on valuation, RSI-14, 50/200-day SMA, key catalysts, and recent risk factors.`,
    );
  }

  function handleAskAboutNews(article: NewsArticleItem): void {
    const primaryTicker = article.tickers[0] ?? "";
    const scope = primaryTicker ? `${primaryTicker} regarding ` : "";
    setMobilePanel("chat");
    void sendPrompt(
      `Analyze the impact on ${scope}this headline: "${article.title}" (${article.publisher}).`,
    );
  }

  async function handleDisconnect(): Promise<void> {
    const res = await logoutScalable();
    if (res.ok) {
      setAuthStatus({ connected: false, expires_at: null });
    } else {
      setBannerError(`Disconnect failed: ${res.error}`);
    }
  }

  async function handleLoadPortfolioSnapshot(): Promise<void> {
    setBannerError(null);
    setMobilePanel("chat");
    const res = await fetchPortfolioSummary();
    if (!res.ok) {
      setBannerError(`Portfolio check failed: ${res.error}`);
      return;
    }
    setMessages((prev) => [
      ...prev,
      {
        id: `p-${Date.now()}`,
        role: "assistant",
        content: "Loaded live Scalable Capital portfolio snapshot and +5% take-profit targets.",
        widgets: [{ kind: "portfolio_summary", summary: res.data }],
        tools: [],
        stages: [],
      },
    ]);
  }

  function handleStop(): void {
    abortRef.current?.abort();
    abortRef.current = null;
    setMessages((prev) =>
      prev.map((m) => ({
        ...m,
        statusText: undefined,
        tools: markAllToolsStopped(m.tools),
      })),
    );
    setIsStreaming(false);
  }

  function handleNewChat(): void {
    handleStop();
    setBannerError(null);
    setMessages([]);
  }

  function handleGoHome(): void {
    handleStop();
    setBannerError(null);
    setInput("");
    setMessages([]);
    setSelectedNewsTicker(null);
    setMobilePanel("chat");
  }

  async function handleCopyMessage(id: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => {
        setCopiedId((cur) => (cur === id ? null : cur));
      }, 1500);
    } catch {
      // Clipboard API unavailable
    }
  }

  async function sendPrompt(promptText: string, forceDeepDebate?: boolean): Promise<void> {
    const trimmed = promptText.trim();
    if (!trimmed || isStreaming) {
      return;
    }

    setBannerError(null);
    const useDeepDebate = forceDeepDebate ?? deepDebate;
    if (forceDeepDebate !== undefined) {
      setDeepDebate(forceDeepDebate);
    }

    const userMsg: UiMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
      widgets: [],
      tools: [],
      stages: [],
    };

    const assistantId = `a-${Date.now()}`;
    const placeholderAssistant: UiMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      widgets: [],
      tools: [],
      stages: [],
      statusText: "Connecting to Trading GPT...",
    };

    const historyForApi: ChatMessage[] = [
      ...messages.map((m) => ({ role: m.role, content: m.content })),
      { role: "user", content: trimmed },
    ];

    setMessages((prev) => [...prev, userMsg, placeholderAssistant]);
    setInput("");
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      for await (const ev of streamChatTurn({
        messages: historyForApi,
        deepDebate: useDeepDebate,
        preferredCurrency: displayCurrency,
        signal: controller.signal,
      })) {
        setMessages((prev) =>
          prev.map((m) => {
            if (m.id !== assistantId) {
              return m;
            }
            switch (ev.type) {
              case "status":
                return {
                  ...m,
                  statusText: ev.message,
                  stages:
                    ev.stage && !m.stages.includes(ev.stage) ? [...m.stages, ev.stage] : m.stages,
                };
              case "tool_start":
                return {
                  ...m,
                  statusText: `Running ${ev.tool}...`,
                  tools: [...m.tools, { name: ev.tool, source: ev.source, done: false }],
                };
              case "tool_result":
                return {
                  ...m,
                  tools: markToolResultDone(m.tools, ev.tool, ev.ok, ev.error),
                };
              case "widget":
                return { ...m, widgets: [...m.widgets, ev.widget] };
              case "token":
                return { ...m, content: m.content + ev.text, statusText: undefined };
              case "error":
                return {
                  ...m,
                  statusText: undefined,
                  tools: markAllToolsStopped(m.tools),
                  content: m.content
                    ? `${m.content}\n\n[Error: ${ev.message}]`
                    : `Error (${ev.code}): ${ev.message}`,
                };
              case "done":
                return { ...m, statusText: undefined, tools: markAllToolsStopped(m.tools) };
            }
          }),
        );
      }
    } finally {
      abortRef.current = null;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId ? { ...m, statusText: undefined, tools: markAllToolsStopped(m.tools) } : m,
        ),
      );
      setIsStreaming(false);
    }
  }

  function handleSubmit(e: FormEvent<HTMLFormElement>): void {
    e.preventDefault();
    void sendPrompt(input);
  }

  return (
    <div className="mx-auto flex h-screen max-w-[1600px] flex-col overflow-hidden px-4 py-4">
      <header className="relative z-30 mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-slate-900/75 px-4 py-3 shadow-lg backdrop-blur-md">
        <div className="shrink-0">
          <div className="flex items-center gap-2.5">
            <h1 className="leading-none">
              <button
                type="button"
                onClick={handleGoHome}
                title="Return to Trading GPT Home"
                className="cursor-pointer bg-gradient-to-r from-sky-400 to-teal-300 bg-clip-text text-xl font-bold text-transparent transition hover:opacity-85 focus:outline-none"
              >
                Trading GPT
              </button>
            </h1>
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
              No Trade Execution
            </span>
            {health?.gemini_model ? (
              <span className="hidden rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[11px] text-slate-300 sm:inline-block">
                {health.gemini_model}
              </span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={handleGoHome}
            title="Return to Trading GPT Home"
            className="mt-0.5 block cursor-pointer text-left text-xs text-slate-400 transition hover:text-slate-200 focus:outline-none"
          >
            Scalable Capital MCP OAuth + Gemini Research &amp; 12-Agent TradingAgents
          </button>
        </div>

        <div className="order-3 w-full lg:order-2 lg:max-w-md lg:flex-1 xl:max-w-lg">
          <StockSearchBar
            watchlistItems={watchlist}
            onToggleWatchlist={handleToggleSearchWatchlist}
            onAnalyzeStock={handleAnalyzeStock}
          />
        </div>

        <div className="order-2 flex flex-wrap items-center gap-2 lg:order-3">
          <div
            role="group"
            aria-label="Display currency"
            className="inline-flex items-center rounded-xl border border-white/15 bg-slate-950/60 p-0.5 text-xs"
          >
            {(["USD", "EUR"] as const).map((ccy) => (
              <button
                key={ccy}
                type="button"
                onClick={() => handleSelectCurrency(ccy)}
                className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                  displayCurrency === ccy
                    ? "bg-sky-400 text-slate-950 shadow-sm"
                    : "text-slate-300 hover:text-white"
                }`}
              >
                {ccy === "USD" ? "$ USD" : "€ EUR"}
              </button>
            ))}
          </div>

          {messages.length > 0 ? (
            <button
              type="button"
              onClick={handleNewChat}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-slate-300 transition hover:bg-white/10"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New Chat
            </button>
          ) : null}

          {health && !health.gemini_configured ? (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-1 text-xs text-amber-200">
              GEMINI_API_KEY missing in .env
            </span>
          ) : null}

          {authStatus.connected ? (
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300">
                <Activity className="h-3.5 w-3.5" />
                Scalable Connected
              </span>
              <button
                type="button"
                onClick={() => {
                  void handleLoadPortfolioSnapshot();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-teal-400/30 bg-teal-500/15 px-3 py-1.5 text-xs font-medium text-teal-200 transition hover:bg-teal-500/25"
              >
                <Briefcase className="h-3.5 w-3.5" />
                Portfolio
              </button>
              <button
                type="button"
                onClick={() => {
                  void handleDisconnect();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-slate-300 transition hover:bg-white/10"
              >
                <LogOut className="h-3.5 w-3.5" />
                Disconnect
              </button>
            </div>
          ) : (
            <a
              href="/api/auth/scalable/login"
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-sky-500 to-teal-400 px-3.5 py-1.5 text-xs font-semibold text-slate-950 shadow transition hover:opacity-90"
            >
              <Link2 className="h-3.5 w-3.5" />
              Connect Scalable Capital
            </a>
          )}
        </div>
      </header>

      <ManualScalableModal
        open={manualConnectOpen}
        onClose={() => setManualConnectOpen(false)}
        onConnected={(status) => {
          setAuthStatus(status);
          setBannerError(null);
        }}
      />

      {needsCurrencyChoice ? (
        <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-400/35 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-100">
          <span>
            Choose your preferred display currency for quotes, watchlist prices, and widgets (switch any time in the header):
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => handleSelectCurrency("USD")}
              className="rounded-lg border border-sky-400/40 bg-sky-400/20 px-3 py-1 font-semibold text-sky-100 transition hover:bg-sky-400 hover:text-slate-950"
            >
              $ USD
            </button>
            <button
              type="button"
              onClick={() => handleSelectCurrency("EUR")}
              className="rounded-lg border border-teal-400/40 bg-teal-400/20 px-3 py-1 font-semibold text-teal-100 transition hover:bg-teal-400 hover:text-slate-950"
            >
              € EUR
            </button>
          </div>
        </div>
      ) : null}

      {bannerError ? (
        <div className="mb-3 flex shrink-0 items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-xs text-rose-200">
          <span className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            {bannerError}
          </span>
          <button
            type="button"
            onClick={() => setBannerError(null)}
            className="text-rose-200 underline"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      <div className="mb-3 flex shrink-0 items-center gap-1.5 rounded-xl border border-white/10 bg-slate-900/70 p-1 xl:hidden">
        <button
          type="button"
          onClick={() => setMobilePanel("chat")}
          className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
            mobilePanel === "chat"
              ? "bg-sky-500/20 text-sky-200"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <MessageSquare className="h-3.5 w-3.5" />
          Chat
        </button>
        <button
          type="button"
          onClick={() => setMobilePanel("watchlist")}
          className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition lg:hidden ${
            mobilePanel === "watchlist"
              ? "bg-sky-500/20 text-sky-200"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Bookmark className="h-3.5 w-3.5" />
          Watchlist ({watchlist.length})
        </button>
        <button
          type="button"
          onClick={() => setMobilePanel("news")}
          className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
            mobilePanel === "news"
              ? "bg-sky-500/20 text-sky-200"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Newspaper className="h-3.5 w-3.5" />
          News ({newsArticles.length})
        </button>
      </div>

      <div className="relative z-10 grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)] gap-4 overflow-hidden lg:grid-cols-[270px_minmax(0,1fr)] xl:grid-cols-[270px_minmax(0,1fr)_340px]">
        <div
          className={`${
            mobilePanel === "watchlist" ? "block" : "hidden"
          } min-h-0 overflow-hidden lg:block`}
        >
          <WatchlistSidebar
            items={watchlist}
            loading={watchlistLoading}
            scalableConnected={authStatus.connected}
            importing={importingHoldings}
            selectedTicker={selectedNewsTicker}
            busyTicker={busyWatchTicker}
            displayCurrency={displayCurrency}
            eurUsdRate={eurUsdRate}
            ratesPerEur={ratesPerEur}
            onSelectTicker={(tk) => {
              setSelectedNewsTicker(tk);
            }}
            onRemoveTicker={handleRemoveWatchlistTicker}
            onImportScalable={handleImportScalableHoldings}
            onAnalyzeTicker={handleAnalyzeStock}
            onRefresh={refreshWatchlistAndNews}
          />
        </div>

        <div
          className={`${
            mobilePanel === "news"
              ? "hidden"
              : mobilePanel === "watchlist"
                ? "hidden lg:flex"
                : "flex"
          } min-h-0 flex-1 flex-col xl:flex`}
        >
          <main className="min-h-0 flex-1 space-y-5 overflow-y-auto pr-1 pb-4">
        {messages.length === 0 ? (
          <div className="rounded-2xl border border-white/10 bg-slate-900/55 p-6 shadow-xl backdrop-blur-md">
            <h2 className="text-base font-semibold text-white">
              Ask any stock, SEC filing, technicals, or Scalable portfolio question
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Market research works immediately for all visitors. Connect your Scalable Capital
              account via OAuth 2.0 + 2FA to unlock live holdings, +5% profit targets, news, and
              price alerts.
            </p>
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {PROMPT_CHIPS.map((chip) => {
                const needsAuth = chip.requiresScalable && !authStatus.connected;
                return (
                  <button
                    key={chip.label}
                    type="button"
                    onClick={() => {
                      if (needsAuth) {
                        setBannerError(
                          "Click 'Connect Scalable Capital' above first to access your personal Scalable account.",
                        );
                        return;
                      }
                      void sendPrompt(chip.prompt, chip.deepDebate);
                    }}
                    className="group flex flex-col items-start rounded-xl border border-white/10 bg-white/[0.04] p-3.5 text-left transition hover:border-sky-400/40 hover:bg-white/[0.08]"
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-white group-hover:text-sky-200">
                        {chip.label}
                      </span>
                      {chip.deepDebate ? (
                        <span className="rounded bg-purple-500/20 px-1.5 py-0.5 text-[10px] font-medium text-purple-200">
                          12-Agent
                        </span>
                      ) : chip.requiresScalable ? (
                        <span className="rounded bg-teal-500/20 px-1.5 py-0.5 text-[10px] font-medium text-teal-200">
                          Scalable MCP
                        </span>
                      ) : null}
                    </div>
                    <span className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
                      {chip.prompt}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const { primaryWidgets, rawBrokerWidgets } = partitionMessageWidgets(msg.widgets);
            const toolSummary = summarizeToolActivity(msg.tools);
            const hasActivity = toolSummary.total > 0 || rawBrokerWidgets.length > 0;
            const activityLabel = formatActivitySummaryText(toolSummary, rawBrokerWidgets.length);

            return (
              <div
                key={msg.id}
                className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                {msg.role === "assistant" ? (
                  <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-sky-400/30 bg-sky-500/15 text-sky-300">
                    <Bot className="h-4 w-4" />
                  </div>
                ) : null}

                <div
                  className={`max-w-4xl space-y-3 ${
                    msg.role === "user"
                      ? "rounded-2xl border border-sky-400/30 bg-sky-500/20 px-4 py-2.5 text-sm text-white shadow"
                      : "min-w-0 flex-1"
                  }`}
                >
                  {toolSummary.activeTools.length > 0 ? (
                    <ToolPillList tools={toolSummary.activeTools} keyPrefix={`${msg.id}-active`} />
                  ) : null}

                  {hasActivity ? (
                    <details className="group/drawer rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2">
                      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[11px] font-medium text-slate-400 transition hover:text-slate-200">
                        <span className="inline-flex flex-wrap items-center gap-1.5">
                          <Terminal className="h-3.5 w-3.5 text-teal-400" />
                          <span>Activity: {activityLabel}</span>
                          {toolSummary.failedCount > 0 ? (
                            <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                              {toolSummary.failedCount} failed
                            </span>
                          ) : null}
                        </span>
                        <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-70 transition-transform group-open/drawer:rotate-180" />
                      </summary>
                      <div className="mt-2.5 space-y-2.5 border-t border-white/10 pt-2.5">
                        {msg.tools.length > 0 ? (
                          <ToolPillList tools={msg.tools} keyPrefix={`${msg.id}-all`} showErrors />
                        ) : null}
                        {rawBrokerWidgets.map((w, idx) => (
                          <WidgetRenderer
                            key={`${msg.id}-raw-${idx}`}
                            widget={w}
                            displayCurrency={displayCurrency}
                            eurUsdRate={eurUsdRate}
                            ratesPerEur={ratesPerEur}
                          />
                        ))}
                      </div>
                    </details>
                  ) : null}

                  {msg.stages.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-purple-200">
                      {msg.stages.map((st, idx) => (
                        <span
                          key={`${st}-${idx}`}
                          className="rounded-md border border-purple-400/30 bg-purple-500/15 px-2 py-0.5"
                        >
                          {idx + 1}. {st}
                        </span>
                      ))}
                    </div>
                  ) : null}

                  {primaryWidgets.map((w, idx) => (
                    <WidgetRenderer
                      key={`${msg.id}-w-${idx}`}
                      widget={w}
                      displayCurrency={displayCurrency}
                      eurUsdRate={eurUsdRate}
                      ratesPerEur={ratesPerEur}
                    />
                  ))}

                  {msg.statusText ? (
                    <div className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-slate-900/60 px-3 py-1.5 text-xs text-slate-300">
                      <span className="h-1.5 w-1.5 animate-ping rounded-full bg-sky-400" />
                      <span>{msg.statusText}</span>
                    </div>
                  ) : null}

                  {msg.content ? (
                    msg.role === "assistant" ? (
                      <div className="group relative rounded-2xl border border-white/10 bg-slate-900/75 p-5 shadow-lg backdrop-blur-md">
                        <button
                          type="button"
                          onClick={() => {
                            void handleCopyMessage(msg.id, msg.content);
                          }}
                          className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] text-slate-400 opacity-0 transition hover:bg-white/10 hover:text-white group-hover:opacity-100"
                        >
                          {copiedId === msg.id ? (
                            <>
                              <Check className="h-3 w-3 text-emerald-300" />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" />
                              Copy
                            </>
                          )}
                        </button>
                        <MarkdownContent content={msg.content} />
                      </div>
                    ) : (
                      <div className="whitespace-pre-wrap">{msg.content}</div>
                    )
                  ) : null}
                </div>

                {msg.role === "user" ? (
                  <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/15 bg-white/10 text-slate-200">
                    <User className="h-4 w-4" />
                  </div>
                ) : null}
              </div>
            );
          })
        )}
            <div ref={endRef} />
          </main>

          <form
            onSubmit={handleSubmit}
            className="mt-3 shrink-0 rounded-2xl border border-white/15 bg-slate-900/90 p-3 shadow-2xl backdrop-blur-xl"
          >
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about any stock, technicals, SEC filings, watchlist, or your Scalable portfolio..."
                className="flex-1 bg-transparent px-2 py-1.5 text-sm text-white placeholder-slate-400 focus:outline-none"
              />

              <div className="flex items-center justify-between gap-2 sm:justify-end">
                <button
                  type="button"
                  onClick={() => setDeepDebate((v) => !v)}
                  title="Enable 12-agent TradingAgents LangGraph Bull vs Bear debate (rate-limited)"
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                    deepDebate
                      ? "border-purple-400/50 bg-purple-500/20 text-purple-200"
                      : "border-white/10 bg-white/5 text-slate-300 hover:bg-white/10"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Deep Debate {deepDebate ? "ON" : "OFF"}
                </button>

                {isStreaming ? (
                  <button
                    type="button"
                    onClick={handleStop}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/80 px-4 py-1.5 text-xs font-semibold text-white transition hover:bg-rose-500"
                  >
                    <Square className="h-3.5 w-3.5" />
                    Stop
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={!input.trim()}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-sky-400 px-4 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-300 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Ask
                  </button>
                )}
              </div>
            </div>
          </form>
        </div>

        <div
          className={`${
            mobilePanel === "news" ? "block" : "hidden"
          } min-h-0 overflow-hidden xl:block`}
        >
          <WatchlistNewsPanel
            articles={newsArticles}
            loading={newsLoading}
            selectedTicker={selectedNewsTicker}
            onClearFilter={() => setSelectedNewsTicker(null)}
            onRefresh={() => refreshNewsForTickers(watchlist.map((i) => i.ticker))}
            onAskAboutNews={handleAskAboutNews}
          />
        </div>
      </div>
    </div>
  );
}
