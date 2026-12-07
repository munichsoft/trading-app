import type { WidgetPayload } from "./types";

export interface ToolActivityItem {
  name: string;
  source: "research" | "scalable_mcp";
  done: boolean;
  ok?: boolean;
  error?: string;
}

export type BrokerDataWidget = Extract<WidgetPayload, { kind: "broker_data" }>;

export interface PartitionedWidgets {
  primaryWidgets: WidgetPayload[];
  rawBrokerWidgets: BrokerDataWidget[];
}

export interface ToolActivitySummary {
  total: number;
  mcpCount: number;
  researchCount: number;
  failedCount: number;
  activeTools: ToolActivityItem[];
}

export function partitionMessageWidgets(widgets: readonly WidgetPayload[]): PartitionedWidgets {
  const rawBrokerWidgets: BrokerDataWidget[] = [];
  const candidates: WidgetPayload[] = [];

  for (const w of widgets) {
    if (w.kind === "broker_data") {
      rawBrokerWidgets.push(w);
    } else {
      candidates.push(w);
    }
  }

  const hasNonEmptyPortfolio = candidates.some(
    (w) => w.kind === "portfolio_summary" && w.summary.holdings.length > 0,
  );

  const primaryWidgets = candidates.filter((w) => {
    if (
      w.kind === "portfolio_summary" &&
      hasNonEmptyPortfolio &&
      w.summary.holdings.length === 0 &&
      w.summary.total_valuation === 0 &&
      w.summary.cash_balance === 0
    ) {
      return false;
    }
    return true;
  });

  return { primaryWidgets, rawBrokerWidgets };
}

export function markToolResultDone(
  tools: readonly ToolActivityItem[],
  toolName: string,
  ok: boolean,
  error?: string,
): ToolActivityItem[] {
  let matched = false;
  return tools.map((t) => {
    if (!matched && t.name === toolName && !t.done) {
      matched = true;
      return error ? { ...t, done: true, ok, error } : { ...t, done: true, ok };
    }
    return t;
  });
}

export function markAllToolsStopped(tools: readonly ToolActivityItem[]): ToolActivityItem[] {
  return tools.map((t) => (t.done ? t : { ...t, done: true, ok: false }));
}

export function summarizeToolActivity(tools: readonly ToolActivityItem[]): ToolActivitySummary {
  let mcpCount = 0;
  let researchCount = 0;
  let failedCount = 0;
  const activeTools: ToolActivityItem[] = [];

  for (const t of tools) {
    if (t.source === "scalable_mcp") {
      mcpCount += 1;
    } else {
      researchCount += 1;
    }
    if (t.done && t.ok === false) {
      failedCount += 1;
    }
    if (!t.done) {
      activeTools.push(t);
    }
  }

  return {
    total: tools.length,
    mcpCount,
    researchCount,
    failedCount,
    activeTools,
  };
}

export function formatActivitySummaryText(
  summary: ToolActivitySummary,
  rawPayloadCount: number,
): string {
  const parts: string[] = [];
  if (summary.total > 0) {
    parts.push(`${summary.total} ${summary.total === 1 ? "tool" : "tools"}`);
  }
  if (summary.mcpCount > 0) {
    parts.push(`${summary.mcpCount} Scalable MCP`);
  }
  if (summary.researchCount > 0) {
    parts.push(`${summary.researchCount} Research`);
  }
  if (rawPayloadCount > 0) {
    parts.push(`${rawPayloadCount} raw ${rawPayloadCount === 1 ? "payload" : "payloads"}`);
  }
  return parts.join(" · ");
}
