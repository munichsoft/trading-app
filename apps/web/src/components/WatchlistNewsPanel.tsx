"use client";

import type { ReactNode } from "react";
import { ExternalLink, Flame, Newspaper, RefreshCw, Sparkles, X } from "lucide-react";

import { filterAndSplitNews, formatRelativeTime } from "@/lib/newsHelpers";
import type { NewsArticleItem } from "@/lib/types";

interface WatchlistNewsPanelProps {
  articles: readonly NewsArticleItem[];
  loading: boolean;
  selectedTicker: string | null;
  onClearFilter: () => void;
  onRefresh: () => Promise<void>;
  onAskAboutNews: (article: NewsArticleItem) => void;
}

function NewsArticleCard({
  article,
  onAskAboutNews,
}: {
  article: NewsArticleItem;
  onAskAboutNews: (article: NewsArticleItem) => void;
}): ReactNode {
  const isImportant = article.importance === "important";
  const timeLabel = formatRelativeTime(article.published_at);

  return (
    <article
      className={`rounded-xl border p-3 transition ${
        isImportant
          ? "border-amber-400/35 bg-amber-500/[0.08] hover:border-amber-400/55"
          : "border-white/10 bg-white/[0.03] hover:border-white/20"
      }`}
    >
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1">
          {isImportant ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
              <Flame className="h-2.5 w-2.5" />
              {article.category_tag}
            </span>
          ) : (
            <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-slate-300">
              {article.category_tag}
            </span>
          )}
          {article.tickers.map((ticker) => (
            <span
              key={`${article.id}-${ticker}`}
              className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-sky-200"
            >
              {ticker}
            </span>
          ))}
        </div>
        {timeLabel ? <span className="text-[10px] text-slate-400">{timeLabel}</span> : null}
      </div>

      {article.url ? (
        <a
          href={article.url}
          target="_blank"
          rel="noreferrer"
          className="group inline-flex items-start gap-1 text-xs font-semibold leading-snug text-white transition hover:text-sky-300"
        >
          <span>{article.title}</span>
          <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 opacity-60 group-hover:opacity-100" />
        </a>
      ) : (
        <div className="text-xs font-semibold leading-snug text-white">{article.title}</div>
      )}

      {article.summary ? (
        <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
          {article.summary}
        </p>
      ) : null}

      <div className="mt-2 flex items-center justify-between gap-2 text-[10px] text-slate-400">
        <span className="truncate">{article.publisher}</span>
        <button
          type="button"
          onClick={() => onAskAboutNews(article)}
          className="inline-flex shrink-0 items-center gap-1 rounded-md border border-white/10 bg-white/5 px-2 py-0.5 font-medium text-sky-300 transition hover:bg-sky-500/20"
        >
          <Sparkles className="h-2.5 w-2.5" />
          Ask AI
        </button>
      </div>
    </article>
  );
}

export function WatchlistNewsPanel({
  articles,
  loading,
  selectedTicker,
  onClearFilter,
  onRefresh,
  onAskAboutNews,
}: WatchlistNewsPanelProps): ReactNode {
  const { important, general } = filterAndSplitNews(articles, selectedTicker);
  const totalCount = important.length + general.length;

  return (
    <aside className="flex h-full flex-col rounded-2xl border border-white/10 bg-slate-900/75 p-3.5 shadow-lg backdrop-blur-md">
      <div className="mb-3 flex items-center justify-between gap-2 border-b border-white/10 pb-2.5">
        <div className="flex items-center gap-2">
          <Newspaper className="h-4 w-4 text-amber-400" />
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-200">
            Watchlist News
          </h2>
          {selectedTicker ? (
            <button
              type="button"
              onClick={onClearFilter}
              className="inline-flex items-center gap-1 rounded-full border border-sky-400/40 bg-sky-500/15 px-2 py-0.5 text-[10px] font-medium text-sky-200 hover:bg-sky-500/25"
            >
              {selectedTicker}
              <X className="h-2.5 w-2.5" />
            </button>
          ) : articles.length > 0 ? (
            <span className="rounded-full border border-white/15 bg-white/10 px-2 py-0.5 text-[10px] font-medium text-slate-300">
              All
            </span>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => {
            void onRefresh();
          }}
          disabled={loading}
          title="Refresh watchlist news"
          className="rounded-lg border border-white/10 bg-white/5 p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white disabled:opacity-40"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto pr-0.5">
        {loading && totalCount === 0 ? (
          <div className="rounded-xl border border-white/5 bg-white/[0.03] px-3 py-5 text-center text-xs text-slate-400">
            Loading latest headlines...
          </div>
        ) : totalCount === 0 ? (
          <div className="rounded-xl border border-dashed border-white/15 bg-white/[0.02] px-3 py-5 text-center text-xs text-slate-400">
            {selectedTicker
              ? `No recent news found for ${selectedTicker}.`
              : "Add stocks to your watchlist to see important catalysts and latest headlines."}
          </div>
        ) : (
          <>
            {important.length > 0 ? (
              <section className="space-y-2">
                <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-amber-300">
                  <span>Important News</span>
                  <span>{important.length}</span>
                </div>
                {important.map((art) => (
                  <NewsArticleCard key={art.id} article={art} onAskAboutNews={onAskAboutNews} />
                ))}
              </section>
            ) : null}

            {general.length > 0 ? (
              <section className="space-y-2">
                <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  <span>Latest Watchlist News</span>
                  <span>{general.length}</span>
                </div>
                {general.map((art) => (
                  <NewsArticleCard key={art.id} article={art} onAskAboutNews={onAskAboutNews} />
                ))}
              </section>
            ) : null}
          </>
        )}
      </div>
    </aside>
  );
}
