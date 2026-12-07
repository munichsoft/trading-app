---
name: stock-comparator-screener
description: >-
  Use this skill whenever the user asks to compare two or more stocks (e.g. Broadcom vs Marvell, 
  AMD vs Nvidia), screen fundamental valuation metrics (Forward P/E, PEG, Revenue Growth, Free Cash Flow), 
  or evaluate alternative investments within the same industry sector.
---

# Stock Comparator & Fundamental Screener Skill

> [!CAUTION]
> **ANALYSIS & RESEARCH ONLY**: This skill provides side-by-side financial metric comparisons. It does not place trades or financial transactions.

## Core Capabilities
1. **Technical Indicators & 200-Day Moving Average (SMA-200 / SMA-50)**:
   - Computes live **200-day Moving Average (SMA-200)**, **50-day Moving Average (SMA-50)**, and 52-week High/Low from 1-year historical chart data (`sc broker chart`).
   - Categorizes technical trend: *🟢 Strong Bullish*, *🟢 Bullish Above 200 SMA*, *🟡 Testing 200 SMA Support*, or *🔴 Below 200 SMA*.
2. **Side-by-Side Fundamental Screening**:
   - Compares Forward P/E, Trailing P/E, PEG Ratio, EV/EBITDA, and Price-to-Sales (P/S).
   - Compares 3-Year CAGR Revenue Growth, Gross Margins, and Free Cash Flow (FCF) conversion.
3. **Consensus Wall Street Targets**:
   - Aggregates average analyst price targets, High/Low ranges, and Buy/Hold/Sell distributions.
3. **Competitive Moat Assessment**:
   - Evaluates technological positioning, supplier concentration, and customer segment overlap.

## Workflow Instructions
1. Run comparison data fetcher:
   ```bash
   python3 .agents/skills/stock-comparator-screener/scripts/compare_stocks.py TICKER1 TICKER2 TICKER3
   ```
2. Supplement with real-time financial search.
3. Present a structured comparative matrix:

| Metric | Company A (Ticker) | Company B (Ticker) | Winner / Edge |
| :--- | :---: | :---: | :---: |
| **Current Market Cap** | $... | $... | — |
| **Forward P/E** | ...x | ...x | ... |
| **Revenue Growth (YoY)** | ...% | ...% | ... |
| **FCF Margin** | ...% | ...% | ... |
| **Analyst Upside Potential** | ...% | ...% | ... |
