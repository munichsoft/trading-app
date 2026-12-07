"use client";

import type { FormEvent, ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  Bot,
  Briefcase,
  Check,
  ChevronDown,
  Copy,
  Link2,
  LogOut,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  Square,
  Terminal,
  User,
} from "lucide-react";

import { MarkdownContent } from "@/components/MarkdownContent";
import { WidgetRenderer } from "@/components/WidgetRenderer";
import {
  fetchHealthStatus,
  fetchPortfolioSummary,
  fetchScalableStatus,
  logoutScalable,
  streamChatTurn,
} from "@/lib/chatClient";
import type { ChatMessage, HealthStatus, ScalableStatus, WidgetPayload } from "@/lib/types";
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
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const authErr = params.get("auth_error");
    if (authErr) {
      setBannerError(`Scalable Capital connection failed: ${authErr}`);
    }
    if (params.has("connected") || params.has("auth_error")) {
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
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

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
    <div className="mx-auto flex min-h-screen max-w-5xl flex-col px-4 py-5">
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-slate-900/75 px-5 py-3.5 shadow-lg backdrop-blur-md">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="bg-gradient-to-r from-sky-400 to-teal-300 bg-clip-text text-xl font-bold text-transparent">
              Trading GPT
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
          <p className="mt-0.5 text-xs text-slate-400">
            Scalable Capital MCP OAuth + Gemini Research &amp; 12-Agent TradingAgents
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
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

      {bannerError ? (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-xs text-rose-200">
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

      <main className="flex-1 space-y-5 overflow-y-auto pb-6">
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
                          <WidgetRenderer key={`${msg.id}-raw-${idx}`} widget={w} />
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
                    <WidgetRenderer key={`${msg.id}-w-${idx}`} widget={w} />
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
        className="sticky bottom-3 rounded-2xl border border-white/15 bg-slate-900/90 p-3 shadow-2xl backdrop-blur-xl"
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
  );
}
