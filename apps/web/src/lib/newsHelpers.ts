import type { NewsArticleItem, WatchlistSidebarItem } from "./types";

export interface SplitNewsGroups {
  important: NewsArticleItem[];
  general: NewsArticleItem[];
}

export function filterAndSplitNews(
  articles: readonly NewsArticleItem[],
  selectedTicker: string | null,
): SplitNewsGroups {
  const cleanTicker = selectedTicker ? selectedTicker.trim().toUpperCase() : "";
  const filtered = cleanTicker
    ? articles.filter((art) => art.tickers.some((t) => t.toUpperCase() === cleanTicker))
    : articles;

  const important: NewsArticleItem[] = [];
  const general: NewsArticleItem[] = [];
  for (const art of filtered) {
    if (art.importance === "important") {
      important.push(art);
    } else {
      general.push(art);
    }
  }
  return { important, general };
}

export function formatRelativeTime(isoDate: string, nowMs: number = Date.now()): string {
  const trimmed = isoDate.trim();
  if (!trimmed) {
    return "";
  }
  const parsedMs = Date.parse(trimmed);
  if (Number.isNaN(parsedMs)) {
    return "";
  }
  const diffSec = Math.max(0, Math.floor((nowMs - parsedMs) / 1000));
  if (diffSec < 60) {
    return "Just now";
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin}m ago`;
  }
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) {
    return `${diffHr}h ago`;
  }
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 14) {
    return `${diffDay}d ago`;
  }
  return new Date(parsedMs).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function isTickerWatched(
  items: readonly WatchlistSidebarItem[],
  symbol: string,
): boolean {
  const clean = symbol.trim().toUpperCase();
  if (!clean) {
    return false;
  }
  return items.some((item) => item.ticker.toUpperCase() === clean);
}
