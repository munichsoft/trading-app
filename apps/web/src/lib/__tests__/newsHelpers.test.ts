import { describe, expect, it } from "vitest";

import {
  filterAndSplitNews,
  formatRelativeTime,
  isTickerWatched,
} from "../newsHelpers";
import type { NewsArticleItem, WatchlistSidebarItem } from "../types";

describe("newsHelpers", () => {
  it("filters by selected ticker and splits important catalysts before general news", () => {
    const articles: NewsArticleItem[] = [
      {
        id: "1",
        tickers: ["MU", "NVDA"],
        title: "MU and NVDA Beat Q3 Earnings Guidance",
        summary: "Strong AI memory demand.",
        publisher: "Reuters",
        published_at: "2026-12-07T12:00:00Z",
        url: "https://example.com/1",
        importance: "important",
        category_tag: "Earnings",
      },
      {
        id: "2",
        tickers: ["GOOGL"],
        title: "Alphabet Launches Gemini Update",
        summary: "Developer announcement.",
        publisher: "TechCrunch",
        published_at: "2026-12-07T11:00:00Z",
        url: "https://example.com/2",
        importance: "important",
        category_tag: "Catalyst",
      },
      {
        id: "3",
        tickers: ["MU"],
        title: "Semiconductor Weekly Roundup",
        summary: "General recap.",
        publisher: "MarketWatch",
        published_at: "2026-12-07T13:00:00Z",
        url: "https://example.com/3",
        importance: "general",
        category_tag: "Market News",
      },
    ];

    const allSplit = filterAndSplitNews(articles, null);
    expect(allSplit.important).toHaveLength(2);
    expect(allSplit.general).toHaveLength(1);

    const muSplit = filterAndSplitNews(articles, "mu");
    expect(muSplit.important.map((a) => a.id)).toEqual(["1"]);
    expect(muSplit.general.map((a) => a.id)).toEqual(["3"]);
  });

  it("formats relative timestamps and checks watched ticker case-insensitively", () => {
    const baseMs = Date.parse("2026-12-07T15:00:00Z");
    expect(formatRelativeTime("2026-12-07T14:45:00Z", baseMs)).toBe("15m ago");
    expect(formatRelativeTime("2026-12-07T12:00:00Z", baseMs)).toBe("3h ago");
    expect(formatRelativeTime("2026-12-05T15:00:00Z", baseMs)).toBe("2d ago");
    expect(formatRelativeTime("", baseMs)).toBe("");

    const items: WatchlistSidebarItem[] = [
      {
        ticker: "NVDA",
        name: "NVIDIA",
        exchange: "NASDAQ",
        isin: "",
        currency: "USD",
        price: 140,
        change_pct: 1.5,
      },
    ];
    expect(isTickerWatched(items, "nvda")).toBe(true);
    expect(isTickerWatched(items, "AVGO")).toBe(false);
  });
});
