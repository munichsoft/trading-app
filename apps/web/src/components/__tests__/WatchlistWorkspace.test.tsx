import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { WatchlistNewsPanel } from "../WatchlistNewsPanel";
import { WatchlistSidebar } from "../WatchlistSidebar";
import { WidgetRenderer } from "../WidgetRenderer";

describe("WatchlistSidebar currency conversion & actions", () => {
  const sampleItems = [
    {
      ticker: "NVDA",
      name: "NVIDIA Corporation",
      exchange: "NMS",
      isin: "",
      currency: "USD",
      price: 108.5,
      change_pct: 2.5,
    },
    {
      ticker: "EUNL.DE",
      name: "Core MSCI World ETF",
      exchange: "GER",
      isin: "IE00B4L5Y983",
      currency: "EUR",
      price: 100.0,
      change_pct: -0.4,
    },
  ];

  it("renders watchlist prices converted into the chosen display currency (EUR vs USD)", () => {
    const eurHtml = renderToStaticMarkup(
      <WatchlistSidebar
        items={sampleItems}
        loading={false}
        scalableConnected={true}
        importing={false}
        selectedTicker={null}
        busyTicker={null}
        displayCurrency="EUR"
        eurUsdRate={1.085}
        onSelectTicker={() => undefined}
        onRemoveTicker={async () => undefined}
        onImportScalable={async () => undefined}
        onAnalyzeTicker={() => undefined}
        onRefresh={async () => undefined}
      />,
    );

    expect(eurHtml).toContain("EUR 100.00");
    expect(eurHtml).toContain("Import Scalable Holdings");
    expect(eurHtml).not.toContain("USD 108.50");

    const chfHtml = renderToStaticMarkup(
      <WatchlistSidebar
        items={[
          {
            ticker: "QBTS.SW",
            name: "D-Wave Quantum",
            exchange: "EBS",
            isin: "",
            currency: "CHF",
            price: 9.35,
            change_pct: -2.1,
          },
        ]}
        loading={false}
        scalableConnected={false}
        importing={false}
        selectedTicker={null}
        busyTicker={null}
        displayCurrency="EUR"
        eurUsdRate={1.085}
        ratesPerEur={{ EUR: 1.0, USD: 1.085, CHF: 0.935 }}
        onSelectTicker={() => undefined}
        onRemoveTicker={async () => undefined}
        onImportScalable={async () => undefined}
        onAnalyzeTicker={() => undefined}
        onRefresh={async () => undefined}
      />,
    );
    expect(chfHtml).toContain("EUR 10.00");
    expect(chfHtml).not.toContain("CHF 9.35");

    const usdHtml = renderToStaticMarkup(
      <WatchlistSidebar
        items={sampleItems}
        loading={false}
        scalableConnected={false}
        importing={false}
        selectedTicker={null}
        busyTicker={null}
        displayCurrency="USD"
        eurUsdRate={1.085}
        onSelectTicker={() => undefined}
        onRemoveTicker={async () => undefined}
        onImportScalable={async () => undefined}
        onAnalyzeTicker={() => undefined}
        onRefresh={async () => undefined}
      />,
    );

    expect(usdHtml).toContain("USD 108.50");
    expect(usdHtml).not.toContain("Import Scalable Holdings");
  });
});

describe("WidgetRenderer currency conversion", () => {
  it("converts stock_metrics price, target, SMAs, and 52W range to EUR when EUR is selected", () => {
    const html = renderToStaticMarkup(
      <WidgetRenderer
        displayCurrency="EUR"
        eurUsdRate={1.085}
        widget={{
          kind: "stock_metrics",
          metrics: {
            ticker: "NVDA",
            name: "NVIDIA Corp",
            currency: "USD",
            price: 108.5,
            pe_forward: 30,
            pe_trailing: 40,
            peg: 1.1,
            target_mean: 217.0,
            target_high: 250,
            target_low: 150,
            recommendation: "BUY",
            next_earnings_date: "2026-05-20",
            rsi_14: 55,
            sma_50: 108.5,
            sma_200: 108.5,
            high_52w: 217.0,
            low_52w: 108.5,
            trend: "Strong Bullish",
            trend_code: "strong_bullish",
          },
        }}
      />,
    );

    expect(html).toContain("EUR 100.00");
    expect(html).toContain("EUR 200.00");
    expect(html).not.toContain("USD 108.50");
  });
});

describe("WatchlistNewsPanel ordering", () => {
  it("renders Important News strictly before Latest Watchlist News, shows All chip, and omits AI summarize header", () => {
    const html = renderToStaticMarkup(
      <WatchlistNewsPanel
        loading={false}
        selectedTicker={null}
        onClearFilter={() => undefined}
        onRefresh={async () => undefined}
        onAskAboutNews={() => undefined}
        articles={[
          {
            id: "gen-1",
            tickers: ["NVDA"],
            title: "Market Recap Today",
            summary: "Overview",
            publisher: "Yahoo",
            published_at: "2026-12-07T14:00:00Z",
            url: "https://example.com/gen",
            importance: "general",
            category_tag: "Market News",
          },
          {
            id: "imp-1",
            tickers: ["MU"],
            title: "Micron Beats Q3 Earnings Guidance",
            summary: "Beat",
            publisher: "Reuters",
            published_at: "2026-12-07T10:00:00Z",
            url: "https://example.com/imp",
            importance: "important",
            category_tag: "Earnings",
          },
        ]}
      />,
    );

    const impIndex = html.indexOf("Important News");
    const impTitleIndex = html.indexOf("Micron Beats Q3 Earnings Guidance");
    const genHeaderIndex = html.indexOf("Latest Watchlist News");
    const genTitleIndex = html.indexOf("Market Recap Today");

    expect(html).toContain(">All<");
    expect(impIndex).toBeGreaterThan(-1);
    expect(genHeaderIndex).toBeGreaterThan(impTitleIndex);
    expect(genTitleIndex).toBeGreaterThan(genHeaderIndex);
    expect(html).not.toContain("Summarize Key Catalysts");
  });
});
