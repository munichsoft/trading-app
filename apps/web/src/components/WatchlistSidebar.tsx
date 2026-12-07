"use client";

import type { ReactNode } from "react";
import { Bookmark, Download, Loader2, RefreshCw, Sparkles, X } from "lucide-react";

import { DEFAULT_EUR_USD_RATE, formatMoney } from "@/lib/formatters";
import type { DisplayCurrency, WatchlistSidebarItem } from "@/lib/types";

interface WatchlistSidebarProps {
  items: readonly WatchlistSidebarItem[];
  loading: boolean;
  scalableConnected: boolean;
  importing: boolean;
  selectedTicker: string | null;
  busyTicker: string | null;
  displayCurrency?: DisplayCurrency;
  eurUsdRate?: number;
  ratesPerEur?: Readonly<Record<string, number>>;
  onSelectTicker: (ticker: string | null) => void;
  onRemoveTicker: (ticker: string) => Promise<void>;
  onImportScalable: () => Promise<void>;
  onAnalyzeTicker: (ticker: string, name: string) => void;
  onRefresh: () => Promise<void>;
}

export function WatchlistSidebar({
  items,
  loading,
  scalableConnected,
  importing,
  selectedTicker,
  busyTicker,
  displayCurrency = "USD",
  eurUsdRate = DEFAULT_EUR_USD_RATE,
  ratesPerEur,
  onSelectTicker,
  onRemoveTicker,
  onImportScalable,
  onAnalyzeTicker,
  onRefresh,
}: WatchlistSidebarProps): ReactNode {
  return (
    <aside className="flex h-full flex-col rounded-2xl border border-white/10 bg-slate-900/75 p-3.5 shadow-lg backdrop-blur-md">
      <div className="mb-3 flex items-center justify-between gap-2 border-b border-white/10 pb-2.5">
        <div className="flex items-center gap-2">
          <Bookmark className="h-4 w-4 text-sky-400" />
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-200">
            Watchlist
          </h2>
          <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-semibold tabular-nums text-slate-300">
            {items.length}
          </span>
        </div>
        <button
          type="button"
          onClick={() => {
            void onRefresh();
          }}
          disabled={loading}
          title="Refresh live watchlist quotes"
          className="rounded-lg border border-white/10 bg-white/5 p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white disabled:opacity-40"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      {scalableConnected ? (
        <button
          type="button"
          disabled={importing}
          onClick={() => {
            void onImportScalable();
          }}
          className="mb-3 inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-teal-400/30 bg-teal-500/10 px-3 py-1.5 text-[11px] font-medium text-teal-200 transition hover:bg-teal-500/20 disabled:opacity-50"
        >
          {importing ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Download className="h-3.5 w-3.5" />
          )}
          Import Scalable Holdings
        </button>
      ) : null}

      {selectedTicker ? (
        <button
          type="button"
          onClick={() => onSelectTicker(null)}
          className="mb-2.5 flex items-center justify-between rounded-xl border border-sky-400/30 bg-sky-500/10 px-2.5 py-1 text-[11px] text-sky-200 transition hover:bg-sky-500/20"
        >
          <span>Filtering news: {selectedTicker}</span>
          <span className="text-[10px] uppercase tracking-wide opacity-80">Show all</span>
        </button>
      ) : null}

      <div className="flex-1 space-y-2 overflow-y-auto pr-0.5">
        {loading && items.length === 0 ? (
          <div className="rounded-xl border border-white/5 bg-white/[0.03] px-3 py-4 text-center text-xs text-slate-400">
            Loading watchlist quotes...
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-dashed border-white/15 bg-white/[0.02] px-3 py-5 text-center text-xs text-slate-400">
            Your watchlist is empty. Search a ticker at the top to add stocks.
          </div>
        ) : (
          items.map((item) => {
            const isSelected = selectedTicker?.toUpperCase() === item.ticker.toUpperCase();
            const isBusy = busyTicker === item.ticker;
            const change = item.change_pct;
            return (
              <div
                key={item.ticker}
                className={`group rounded-xl border p-2.5 transition ${
                  isSelected
                    ? "border-sky-400/50 bg-sky-500/15 shadow"
                    : "border-white/10 bg-white/[0.03] hover:border-white/20 hover:bg-white/[0.06]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onSelectTicker(isSelected ? null : item.ticker)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold text-white">{item.ticker}</span>
                      {item.exchange ? (
                        <span className="truncate rounded bg-white/10 px-1 py-0.5 text-[9px] text-slate-400">
                          {item.exchange}
                        </span>
                      ) : null}
                    </div>
                    <div className="truncate text-[11px] text-slate-400">{item.name}</div>
                  </button>

                  <div className="shrink-0 text-right tabular-nums">
                    <div className="text-xs font-semibold text-white">
                      {formatMoney(
                        item.price,
                        item.currency,
                        displayCurrency,
                        eurUsdRate,
                        ratesPerEur,
                      )}
                    </div>
                    {change !== null ? (
                      <div
                        className={`text-[10px] font-medium ${
                          change >= 0 ? "text-emerald-300" : "text-rose-300"
                        }`}
                      >
                        {change >= 0 ? "+" : ""}
                        {change.toFixed(2)}%
                      </div>
                    ) : (
                      <div className="text-[10px] text-slate-500">—</div>
                    )}
                  </div>
                </div>

                <div className="mt-2 flex items-center justify-between gap-1 border-t border-white/5 pt-1.5">
                  <button
                    type="button"
                    onClick={() => onAnalyzeTicker(item.ticker, item.name)}
                    className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-medium text-sky-300 transition hover:bg-sky-500/15"
                  >
                    <Sparkles className="h-3 w-3" />
                    Analyze
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => {
                      void onRemoveTicker(item.ticker);
                    }}
                    title={`Remove ${item.ticker} from watchlist`}
                    className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[10px] text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300 disabled:opacity-40"
                  >
                    {isBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <X className="h-3 w-3" />}
                    Remove
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
