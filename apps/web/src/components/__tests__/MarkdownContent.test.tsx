import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { MarkdownContent } from "../MarkdownContent";
import { computeUpsidePct, rsiBadgeTone } from "../../lib/formatters";

describe("MarkdownContent", () => {
  it("renders headings, bold, lists, GFM tables, and italic notes into HTML elements", () => {
    const md = [
      "### Key Takeaways & Institutional Analysis",
      "",
      "1. **Valuation & Growth:**",
      "   * **NVDA** trades at **8.36x** Forward P/E.",
      "",
      "| Metric | Value |",
      "| :--- | :--- |",
      "| Price | USD 285.39 |",
      "",
      "---",
      "",
      "*Note: All investment decisions are yours alone.*",
    ].join("\n");

    const html = renderToStaticMarkup(<MarkdownContent content={md} />);
    expect(html).toContain("<h3");
    expect(html).toContain("Key Takeaways &amp; Institutional Analysis");
    expect(html).toContain("<strong");
    expect(html).toContain("NVDA");
    expect(html).toContain("<table");
    expect(html).toContain("<th");
    expect(html).toContain("<hr");
    expect(html).toContain("<em");
  });
});

describe("formatters", () => {
  it("computes upside percentage cleanly and guards zero/null inputs", () => {
    expect(computeUpsidePct(200, 250)).toBe(25);
    expect(computeUpsidePct(285.39, 394.39)).toBe(38.19);
    expect(computeUpsidePct(100, 80)).toBe(-20);
    expect(computeUpsidePct(0, 100)).toBeNull();
    expect(computeUpsidePct(100, null)).toBeNull();
  });

  it("classifies RSI zones accurately", () => {
    expect(rsiBadgeTone(26.1)).toBe("oversold");
    expect(rsiBadgeTone(74.5)).toBe("overbought");
    expect(rsiBadgeTone(44.9)).toBe("neutral");
    expect(rsiBadgeTone(null)).toBe("neutral");
  });
});
