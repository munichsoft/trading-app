"use client";

import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { Check, Loader2, Plus, Search, Sparkles, X } from "lucide-react";

import { searchStocks } from "@/lib/chatClient";
import { isTickerWatched } from "@/lib/newsHelpers";
import type { StockSearchItem, WatchlistSidebarItem } from "@/lib/types";

interface StockSearchBarProps {
  watchlistItems: readonly WatchlistSidebarItem[];
  onToggleWatchlist: (item: StockSearchItem) => Promise<void>;
  onAnalyzeStock: (symbol: string, name: string) => void;
}

export function StockSearchBar({
  watchlistItems,
  onToggleWatchlist,
  onAnalyzeStock,
}: StockSearchBarProps): ReactNode {
  const [query, setQuery] = useState<string>("");
  const [results, setResults] = useState<StockSearchItem[]>([]);
  const [open, setOpen] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [togglingSymbol, setTogglingSymbol] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const dismissedRef = useRef<boolean>(false);

  useEffect(() => {
    function handleOutsideClick(ev: MouseEvent): void {
      if (containerRef.current && ev.target instanceof Node && !containerRef.current.contains(ev.target)) {
        dismissedRef.current = true;
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
    };
  }, []);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      setLoading(false);
      setErrorMsg(null);
      return;
    }

    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      setErrorMsg(null);
      void searchStocks(trimmed).then((res) => {
        if (cancelled) {
          return;
        }
        setLoading(false);
        if (res.ok) {
          setResults(res.data);
          if (!dismissedRef.current) {
            setOpen(true);
          }
        } else {
          setResults([]);
          setErrorMsg(res.error);
          if (!dismissedRef.current) {
            setOpen(true);
          }
        }
      });
    }, 280);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query]);

  async function handleToggle(item: StockSearchItem): Promise<void> {
    setTogglingSymbol(item.symbol);
    try {
      await onToggleWatchlist(item);
    } finally {
      setTogglingSymbol((cur) => (cur === item.symbol ? null : cur));
    }
  }

  return (
    <div ref={containerRef} className="relative w-full md:max-w-sm">
      <div className="flex items-center gap-2 rounded-xl border border-white/15 bg-slate-950/75 px-3 py-1.5 text-xs transition focus-within:border-sky-400/60">
        {loading ? (
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-sky-400" />
        ) : (
          <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
        )}
        <input
          type="text"
          value={query}
          onFocus={() => {
            dismissedRef.current = false;
            if (query.trim()) {
              setOpen(true);
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              dismissedRef.current = true;
              setOpen(false);
            }
          }}
          onChange={(e) => {
            dismissedRef.current = false;
            setQuery(e.target.value);
          }}
          placeholder="Search stock (NVDA, Micron, SAP.DE)..."
          aria-label="Search stocks to watch or analyze"
          className="w-full bg-transparent text-xs text-slate-100 placeholder-slate-500 focus:outline-none"
        />
        {query ? (
          <button
            type="button"
            onClick={() => {
              dismissedRef.current = false;
              setQuery("");
              setResults([]);
              setOpen(false);
            }}
            aria-label="Clear stock search"
            className="rounded p-0.5 text-slate-400 hover:bg-white/10 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {open && query.trim() ? (
        <div className="absolute left-0 right-0 top-full z-40 mt-2 max-h-80 overflow-y-auto rounded-2xl border border-white/15 bg-slate-900/95 p-1.5 shadow-2xl backdrop-blur-xl">
          {errorMsg ? (
            <div className="px-3 py-2 text-xs text-rose-300">Search error: {errorMsg}</div>
          ) : loading && results.length === 0 ? (
            <div className="px-3 py-2.5 text-xs text-slate-400">Searching markets...</div>
          ) : results.length === 0 ? (
            <div className="px-3 py-2.5 text-xs text-slate-400">
              No matching instruments found for &ldquo;{query.trim()}&rdquo;.
            </div>
          ) : (
            results.map((item) => {
              const watched = isTickerWatched(watchlistItems, item.symbol);
              const busy = togglingSymbol === item.symbol;
              return (
                <div
                  key={`${item.symbol}-${item.exchange}`}
                  className="flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 transition hover:bg-white/[0.06]"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold text-white">{item.symbol}</span>
                      {item.exchange ? (
                        <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-slate-300">
                          {item.exchange}
                        </span>
                      ) : null}
                      {item.sector ? (
                        <span className="truncate text-[10px] text-slate-400">{item.sector}</span>
                      ) : null}
                    </div>
                    <div className="truncate text-[11px] text-slate-400">{item.name}</div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        void handleToggle(item);
                      }}
                      className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                        watched
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200 hover:bg-rose-500/15 hover:text-rose-200 hover:border-rose-500/40"
                          : "border-sky-400/35 bg-sky-500/15 text-sky-200 hover:bg-sky-500/25"
                      }`}
                    >
                      {busy ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : watched ? (
                        <Check className="h-3 w-3" />
                      ) : (
                        <Plus className="h-3 w-3" />
                      )}
                      {watched ? "Watched" : "Watch"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onAnalyzeStock(item.symbol, item.name);
                        setOpen(false);
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-white/10"
                    >
                      <Sparkles className="h-3 w-3 text-amber-300" />
                      Ask AI
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      ) : null}
    </div>
  );
}
