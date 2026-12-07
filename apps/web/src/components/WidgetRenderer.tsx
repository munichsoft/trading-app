"use client";

import type { ReactNode } from "react";
import { Briefcase, ExternalLink, ShieldCheck, TrendingUp } from "lucide-react";

import { MarkdownContent } from "@/components/MarkdownContent";
import {
  computeUpsidePct,
  convertCurrencyAmount,
  DEFAULT_EUR_USD_RATE,
  formatMoney,
  formatNum,
  rsiBadgeTone,
  type RsiTone,
} from "@/lib/formatters";
import type { DisplayCurrency, StockMetrics, TrendCode, WidgetPayload } from "@/lib/types";

const TREND_BADGE_MAP: Record<TrendCode, string> = {
  strong_bullish: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  bullish: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  testing_200_sma: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  below_200_sma: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  insufficient_history: "border-slate-500/40 bg-slate-500/15 text-slate-300",
};

const RSI_COLOR_MAP: Record<RsiTone, string> = {
  oversold: "text-emerald-300",
  overbought: "text-rose-300",
  neutral: "text-white",
};

function signalBadgeClass(signal: string): string {
  const upper = signal.toUpperCase();
  if (upper === "BUY" || upper === "OVERWEIGHT") {
    return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  }
  if (upper === "HOLD") {
    return "border-sky-500/40 bg-sky-500/15 text-sky-300";
  }
  if (upper === "UNDERWEIGHT" || upper === "SELL") {
    return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  }
  return "border-amber-500/40 bg-amber-500/15 text-amber-300";
}

function MetricsCard({
  m,
  displayCurrency,
  eurUsdRate,
  ratesPerEur,
}: {
  m: StockMetrics;
  displayCurrency: DisplayCurrency;
  eurUsdRate: number;
  ratesPerEur?: Readonly<Record<string, number>>;
}): ReactNode {
  const upside = computeUpsidePct(m.price, m.target_mean);
  const rsiTone = rsiBadgeTone(m.rsi_14);

  return (
    <div className="rounded-2xl border border-white/10 bg-slate-900/75 p-4 shadow-lg backdrop-blur-md">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-base font-semibold text-white">{m.name}</span>
            <span className="rounded-md bg-sky-500/15 px-2 py-0.5 text-xs font-semibold text-sky-300">
              {m.ticker}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Consensus: <span className="text-slate-200">{m.recommendation}</span> • Next Earnings:{" "}
            <span className="text-slate-200">{m.next_earnings_date ?? "N/A"}</span>
          </p>
        </div>
        <span
          className={`rounded-full border px-2.5 py-1 text-xs font-medium ${TREND_BADGE_MAP[m.trend_code]}`}
        >
          {m.trend}
        </span>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2.5 tabular-nums sm:grid-cols-4">
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Price</div>
          <div className="mt-1 text-sm font-semibold text-white">
            {formatMoney(m.price, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Fwd P/E • PEG</div>
          <div className="mt-1 text-sm font-semibold text-white">
            {formatNum(m.pe_forward, "", "x")} • {formatNum(m.peg)}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">14-Day RSI</div>
          <div className={`mt-1 text-sm font-semibold ${RSI_COLOR_MAP[rsiTone]}`}>
            {formatNum(m.rsi_14)}
            {rsiTone === "oversold" ? (
              <span className="ml-1.5 text-[10px] font-medium text-emerald-300/80">Oversold</span>
            ) : rsiTone === "overbought" ? (
              <span className="ml-1.5 text-[10px] font-medium text-rose-300/80">Overbought</span>
            ) : null}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Wall St Target</div>
          <div className="mt-1 flex items-baseline gap-1.5 text-sm font-semibold text-teal-300">
            <span>
              {formatMoney(m.target_mean, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
            </span>
            {upside !== null ? (
              <span className={`text-[11px] ${upside >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                ({upside >= 0 ? "+" : ""}
                {upside.toFixed(1)}%)
              </span>
            ) : null}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">50-Day SMA</div>
          <div className="mt-1 text-sm font-medium text-slate-200">
            {formatMoney(m.sma_50, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">200-Day SMA</div>
          <div className="mt-1 text-sm font-medium text-slate-200">
            {formatMoney(m.sma_200, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">52W Low</div>
          <div className="mt-1 text-sm font-medium text-slate-200">
            {formatMoney(m.low_52w, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
          </div>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.04] p-2.5">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">52W High</div>
          <div className="mt-1 text-sm font-medium text-slate-200">
            {formatMoney(m.high_52w, m.currency, displayCurrency, eurUsdRate, ratesPerEur)}
          </div>
        </div>
      </div>
    </div>
  );
}

export function WidgetRenderer({
  widget,
  displayCurrency = "USD",
  eurUsdRate = DEFAULT_EUR_USD_RATE,
  ratesPerEur,
}: {
  widget: WidgetPayload;
  displayCurrency?: DisplayCurrency;
  eurUsdRate?: number;
  ratesPerEur?: Readonly<Record<string, number>>;
}): ReactNode {
  switch (widget.kind) {
    case "stock_metrics":
      return (
        <MetricsCard
          m={widget.metrics}
          displayCurrency={displayCurrency}
          eurUsdRate={eurUsdRate}
          ratesPerEur={ratesPerEur}
        />
      );

    case "comparison_table":
      return (
        <div className="overflow-x-auto rounded-2xl border border-white/10 bg-slate-900/75 p-4 shadow-lg backdrop-blur-md">
          <div className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-300">
            <TrendingUp className="h-4 w-4" />
            Stock Comparison Matrix
          </div>
          <table className="w-full min-w-[700px] border-collapse text-left text-xs tabular-nums">
            <thead>
              <tr className="border-b border-white/10 text-slate-400">
                <th className="py-2 pr-3">Ticker</th>
                <th className="py-2 pr-3">Price</th>
                <th className="py-2 pr-3">Fwd P/E</th>
                <th className="py-2 pr-3">PEG</th>
                <th className="py-2 pr-3">RSI-14</th>
                <th className="py-2 pr-3">SMA 50 / 200</th>
                <th className="py-2 pr-3">Target</th>
                <th className="py-2">Trend</th>
              </tr>
            </thead>
            <tbody>
              {widget.items.map((item) => {
                const upside = computeUpsidePct(item.price, item.target_mean);
                const rsiTone = rsiBadgeTone(item.rsi_14);
                return (
                  <tr
                    key={item.ticker}
                    className="border-b border-white/5 text-slate-200 transition hover:bg-white/[0.02]"
                  >
                    <td className="py-2.5 pr-3 font-semibold text-white">
                      {item.ticker}
                      <div className="text-[11px] font-normal text-slate-400">{item.name}</div>
                    </td>
                    <td className="py-2.5 pr-3">
                      {formatMoney(item.price, item.currency, displayCurrency, eurUsdRate, ratesPerEur)}
                    </td>
                    <td className="py-2.5 pr-3">{formatNum(item.pe_forward, "", "x")}</td>
                    <td className="py-2.5 pr-3">{formatNum(item.peg)}</td>
                    <td className={`py-2.5 pr-3 font-medium ${RSI_COLOR_MAP[rsiTone]}`}>
                      {formatNum(item.rsi_14)}
                    </td>
                    <td className="py-2.5 pr-3">
                      {formatMoney(item.sma_50, item.currency, displayCurrency, eurUsdRate, ratesPerEur)}{" "}
                      /{" "}
                      {formatMoney(
                        item.sma_200,
                        item.currency,
                        displayCurrency,
                        eurUsdRate,
                        ratesPerEur,
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-teal-300">
                      {formatMoney(
                        item.target_mean,
                        item.currency,
                        displayCurrency,
                        eurUsdRate,
                        ratesPerEur,
                      )}
                      {upside !== null ? (
                        <span
                          className={`ml-1 text-[10px] ${
                            upside >= 0 ? "text-emerald-300" : "text-rose-300"
                          }`}
                        >
                          ({upside >= 0 ? "+" : ""}
                          {upside.toFixed(1)}%)
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2.5">
                      <span
                        className={`inline-block rounded-full border px-2 py-0.5 text-[11px] ${TREND_BADGE_MAP[item.trend_code]}`}
                      >
                        {item.trend}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      );

    case "sec_filings":
      return (
        <div className="rounded-2xl border border-white/10 bg-slate-900/75 p-4 shadow-lg backdrop-blur-md">
          <div className="mb-3 flex items-center justify-between">
            <div className="text-sm font-semibold text-white">
              SEC EDGAR Filings: {widget.data.entity_name} ({widget.data.ticker})
            </div>
            <span className="rounded-md bg-white/10 px-2 py-0.5 text-xs text-slate-300">
              CIK {widget.data.cik || "N/A"}
            </span>
          </div>
          {widget.data.filings.length === 0 ? (
            <p className="text-xs text-slate-400">No recent 10-K/10-Q/8-K filings returned.</p>
          ) : (
            <div className="space-y-2">
              {widget.data.filings.map((f) => (
                <div
                  key={`${f.accession_number}-${f.form}`}
                  className="rounded-xl border border-white/5 bg-white/[0.04] p-3 text-xs text-slate-200"
                >
                  <a
                    href={f.document_url || "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-between transition hover:text-sky-300"
                  >
                    <span>
                      <strong className="text-sky-300">{f.form}</strong> • Filed {f.filing_date}
                    </span>
                    <ExternalLink className="h-3.5 w-3.5 text-slate-400" />
                  </a>
                  {f.excerpt ? (
                    <p className="mt-2 line-clamp-3 text-[11px] leading-relaxed text-slate-400">
                      {f.excerpt}
                    </p>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </div>
      );

    case "watchlist_table":
      return (
        <div className="overflow-x-auto rounded-2xl border border-white/10 bg-slate-900/75 p-4 shadow-lg backdrop-blur-md">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-teal-300">
            Watchlist Entry Zone Analysis
          </div>
          <table className="w-full min-w-[560px] border-collapse text-left text-xs tabular-nums">
            <thead>
              <tr className="border-b border-white/10 text-slate-400">
                <th className="py-2 pr-3">Ticker</th>
                <th className="py-2 pr-3">Live ({displayCurrency})</th>
                <th className="py-2 pr-3">Entry Zone ({displayCurrency})</th>
                <th className="py-2 pr-3">Distance</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {widget.items.map((w) => {
                const livePrimary = convertCurrencyAmount(
                  w.price_usd,
                  "USD",
                  displayCurrency,
                  eurUsdRate,
                  ratesPerEur,
                );
                const otherCurrency: DisplayCurrency = displayCurrency === "EUR" ? "USD" : "EUR";
                const liveSecondary = convertCurrencyAmount(
                  w.price_usd,
                  "USD",
                  otherCurrency,
                  eurUsdRate,
                  ratesPerEur,
                );
                const lowConverted = convertCurrencyAmount(
                  w.entry_low_usd,
                  "USD",
                  displayCurrency,
                  eurUsdRate,
                  ratesPerEur,
                );
                const highConverted = convertCurrencyAmount(
                  w.entry_high_usd,
                  "USD",
                  displayCurrency,
                  eurUsdRate,
                  ratesPerEur,
                );
                return (
                  <tr key={w.ticker} className="border-b border-white/5 text-slate-200">
                    <td className="py-2 pr-3 font-semibold text-white">{w.ticker}</td>
                    <td className="py-2 pr-3">
                      {livePrimary.currency} {livePrimary.amount.toFixed(2)} ({liveSecondary.currency}{" "}
                      {liveSecondary.amount.toFixed(2)})
                    </td>
                    <td className="py-2 pr-3">
                      {lowConverted.currency} {lowConverted.amount.toFixed(2)} –{" "}
                      {highConverted.amount.toFixed(2)}
                    </td>
                    <td className="py-2 pr-3">{w.distance_pct.toFixed(2)}%</td>
                    <td className="py-2 font-medium text-sky-300">{w.status}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      );

    case "portfolio_summary": {
      const s = widget.summary;
      return (
        <div className="rounded-2xl border border-teal-400/25 bg-slate-900/80 p-4 shadow-lg backdrop-blur-md">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Briefcase className="h-4 w-4 text-teal-300" />
              Scalable Capital Portfolio &amp; +5% Targets
            </div>
            {s.total_valuation > 0 ? (
              <span className="text-xs font-semibold tabular-nums text-teal-300">
                Total:{" "}
                {formatMoney(
                  s.total_valuation,
                  s.currency,
                  displayCurrency,
                  eurUsdRate,
                  ratesPerEur,
                )}{" "}
                • Cash:{" "}
                {formatMoney(
                  s.cash_balance,
                  s.currency,
                  displayCurrency,
                  eurUsdRate,
                  ratesPerEur,
                )}
              </span>
            ) : null}
          </div>

          {s.holdings.length === 0 ? (
            <p className="mt-3 text-xs text-slate-400">No holdings returned.</p>
          ) : (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[600px] border-collapse text-left text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-white/10 text-slate-400">
                    <th className="py-2 pr-3">Asset</th>
                    <th className="py-2 pr-3">Qty</th>
                    <th className="py-2 pr-3">FIFO</th>
                    <th className="py-2 pr-3">Quote</th>
                    <th className="py-2 pr-3">Unrealized P&amp;L</th>
                    <th className="py-2">+5% Target</th>
                  </tr>
                </thead>
                <tbody>
                  {s.holdings.map((h, idx) => {
                    const convertedPnl = convertCurrencyAmount(
                      h.unrealized_pnl,
                      s.currency,
                      displayCurrency,
                      eurUsdRate,
                      ratesPerEur,
                    );
                    return (
                      <tr
                        key={`${h.isin}-${h.name}-${idx}`}
                        className="border-b border-white/5 text-slate-200"
                      >
                        <td className="py-2 pr-3 font-semibold text-white">
                          {h.name}
                          <div className="text-[11px] font-normal text-slate-400">{h.isin}</div>
                        </td>
                        <td className="py-2 pr-3">{h.quantity.toFixed(2)}</td>
                        <td className="py-2 pr-3">
                          {formatMoney(
                            h.fifo_price,
                            s.currency,
                            displayCurrency,
                            eurUsdRate,
                            ratesPerEur,
                          )}
                        </td>
                        <td className="py-2 pr-3">
                          {formatMoney(
                            h.current_quote,
                            s.currency,
                            displayCurrency,
                            eurUsdRate,
                            ratesPerEur,
                          )}
                        </td>
                        <td
                          className={`py-2 pr-3 font-medium ${
                            h.unrealized_pnl >= 0 ? "text-emerald-300" : "text-rose-300"
                          }`}
                        >
                          {convertedPnl.amount >= 0 ? "+" : "-"}
                          {convertedPnl.currency} {Math.abs(convertedPnl.amount).toFixed(2)} (
                          {h.return_pct >= 0 ? "+" : ""}
                          {h.return_pct.toFixed(2)}%)
                        </td>
                        <td className="py-2">
                          {h.reached_5pct ? (
                            <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
                              Target Hit
                            </span>
                          ) : (
                            <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] text-sky-300">
                              {formatMoney(
                                h.target_5pct_price,
                                s.currency,
                                displayCurrency,
                                eurUsdRate,
                                ratesPerEur,
                              )}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      );
    }

    case "deep_debate":
      return (
        <div className="rounded-2xl border border-sky-400/30 bg-slate-900/80 p-4 shadow-lg backdrop-blur-md">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
            <div>
              <div className="text-sm font-semibold text-white">
                TradingAgents 12-Node Consensus: {widget.debate.ticker}
              </div>
              <div className="text-xs text-slate-400">As of {widget.debate.trade_date}</div>
            </div>
            <span
              className={`rounded-full border px-3 py-1 text-xs font-bold ${signalBadgeClass(widget.debate.signal)}`}
            >
              {widget.debate.signal}
            </span>
          </div>
          <div className="mt-3 space-y-2 text-xs text-slate-300">
            {widget.debate.investment_plan ? (
              <details open className="rounded-xl border border-white/5 bg-white/[0.04] p-3">
                <summary className="cursor-pointer font-semibold text-sky-300">
                  Research Manager &amp; Investment Plan
                </summary>
                <div className="mt-2">
                  <MarkdownContent content={widget.debate.investment_plan} />
                </div>
              </details>
            ) : null}
            {widget.debate.fundamentals_report ? (
              <details className="rounded-xl border border-white/5 bg-white/[0.04] p-3">
                <summary className="cursor-pointer font-semibold text-slate-200">
                  Fundamentals Analyst Report
                </summary>
                <div className="mt-2">
                  <MarkdownContent content={widget.debate.fundamentals_report} />
                </div>
              </details>
            ) : null}
            {widget.debate.market_report ? (
              <details className="rounded-xl border border-white/5 bg-white/[0.04] p-3">
                <summary className="cursor-pointer font-semibold text-slate-200">
                  Market &amp; Technical Report
                </summary>
                <div className="mt-2">
                  <MarkdownContent content={widget.debate.market_report} />
                </div>
              </details>
            ) : null}
            {widget.debate.final_trade_decision ? (
              <details className="rounded-xl border border-white/5 bg-white/[0.04] p-3">
                <summary className="cursor-pointer font-semibold text-teal-300">
                  Portfolio Manager Final Decision
                </summary>
                <div className="mt-2">
                  <MarkdownContent content={widget.debate.final_trade_decision} />
                </div>
              </details>
            ) : null}
          </div>
        </div>
      );

    case "broker_data":
      return (
        <details className="rounded-2xl border border-teal-400/25 bg-slate-900/75 p-4 backdrop-blur-md">
          <summary className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-teal-300">
            <ShieldCheck className="h-4 w-4" />
            Scalable Capital MCP Data: {widget.tool}
          </summary>
          <pre className="mt-3 max-h-64 overflow-auto rounded-xl bg-black/40 p-3 text-[11px] text-slate-300">
            {JSON.stringify(widget.data, null, 2)}
          </pre>
        </details>
      );
  }
}
