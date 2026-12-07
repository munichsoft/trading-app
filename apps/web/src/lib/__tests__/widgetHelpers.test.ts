import { describe, expect, it } from "vitest";

import {
  formatActivitySummaryText,
  markAllToolsStopped,
  markToolResultDone,
  partitionMessageWidgets,
  summarizeToolActivity,
  type ToolActivityItem,
} from "../widgetHelpers";
import type { WidgetPayload } from "../types";

describe("widgetHelpers", () => {
  it("separates raw broker_data widgets from primary visual widgets and drops zeroed empty portfolio summaries", () => {
    const nonEmptyPortfolio: WidgetPayload = {
      kind: "portfolio_summary",
      summary: {
        currency: "EUR",
        total_valuation: 5000,
        securities_valuation: 4000,
        crypto_valuation: 0,
        cash_balance: 1000,
        buying_power: 1000,
        holdings: [
          {
            name: "Nvidia",
            isin: "US67066G1040",
            quantity: 4,
            fifo_price: 100,
            current_quote: 110,
            valuation: 440,
            unrealized_pnl: 40,
            return_pct: 10,
            target_5pct_price: 105,
            reached_5pct: true,
          },
        ],
      },
    };
    const zeroedPortfolio: WidgetPayload = {
      kind: "portfolio_summary",
      summary: {
        currency: "EUR",
        total_valuation: 0,
        securities_valuation: 0,
        crypto_valuation: 0,
        cash_balance: 0,
        buying_power: 0,
        holdings: [],
      },
    };
    const cashOnlyPortfolio: WidgetPayload = {
      kind: "portfolio_summary",
      summary: {
        currency: "EUR",
        total_valuation: 1200,
        securities_valuation: 0,
        crypto_valuation: 0,
        cash_balance: 1200,
        buying_power: 1200,
        holdings: [],
      },
    };
    const rawOverview: WidgetPayload = {
      kind: "broker_data",
      tool: "get_portfolio_overview",
      data: { totalValuation: 5000 },
    };

    const result = partitionMessageWidgets([rawOverview, zeroedPortfolio, nonEmptyPortfolio]);
    expect(result.rawBrokerWidgets).toHaveLength(1);
    expect(result.rawBrokerWidgets[0]?.tool).toBe("get_portfolio_overview");
    expect(result.primaryWidgets).toHaveLength(1);
    expect(result.primaryWidgets[0]).toEqual(nonEmptyPortfolio);

    // Keeps cash-only portfolio card when cash_balance > 0
    const cashOnlyResult = partitionMessageWidgets([cashOnlyPortfolio]);
    expect(cashOnlyResult.primaryWidgets).toHaveLength(1);
  });

  it("summarizes tool activity, marks first matching tool done, stops pending tools on abort, and formats summary text", () => {
    const initial: ToolActivityItem[] = [
      { name: "get_portfolio_holdings", source: "scalable_mcp", done: false },
      { name: "get_portfolio_holdings", source: "scalable_mcp", done: false },
      { name: "get_quick_metrics", source: "research", done: false },
    ];

    const step1 = markToolResultDone(initial, "get_portfolio_holdings", false, "Missing portfolio_id");
    expect(step1[0]?.done).toBe(true);
    expect(step1[0]?.ok).toBe(false);
    expect(step1[0]?.error).toBe("Missing portfolio_id");
    expect(step1[1]?.done).toBe(false);

    // Unmatched tool name leaves list unchanged
    const stepUnmatched = markToolResultDone(step1, "non_existent", true);
    expect(stepUnmatched[1]?.done).toBe(false);

    const summaryBeforeStop = summarizeToolActivity(step1);
    expect(summaryBeforeStop.total).toBe(3);
    expect(summaryBeforeStop.mcpCount).toBe(2);
    expect(summaryBeforeStop.researchCount).toBe(1);
    expect(summaryBeforeStop.failedCount).toBe(1);
    expect(summaryBeforeStop.activeTools).toHaveLength(2);
    expect(formatActivitySummaryText(summaryBeforeStop, 2)).toBe(
      "3 tools · 2 Scalable MCP · 1 Research · 2 raw payloads",
    );

    const stopped = markAllToolsStopped(step1);
    expect(stopped[0]?.ok).toBe(false);
    expect(stopped[1]?.done).toBe(true);
    expect(stopped[1]?.ok).toBe(false);
    expect(summarizeToolActivity(stopped).activeTools).toHaveLength(0);
  });
});
