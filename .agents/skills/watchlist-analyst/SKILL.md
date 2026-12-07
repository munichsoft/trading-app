---
name: watchlist-analyst
description: >-
  Use this skill whenever the user shares a stock watchlist, PDF link (e.g. Papermark, DocSend), 
  presentation slide, or list of stock trade setups and wants to extract entry levels, compare against 
  today's live market prices, compute distances to entry zones, and set price alerts on Scalable Capital.
---

# Watchlist & Trade Entry Analyst Skill

> [!CAUTION]
> **STRICT SAFETY CONSTRAINT**: This skill and agent MUST NEVER place buy/sell orders, submit trades, or execute financial transactions. It is strictly limited to reading documents, monitoring live market prices, calculating entry distances, and managing price alerts.

## Core Capabilities
1. **Document Ingestion**: Read PDF/Web presentations (via browser agent or URL reader) and extract:
   - Ticker & Company Name
   - Watchlist baseline price
   - Key Entry Price Levels / Accumulation Zones (for monitoring only)
   - Stop Loss (SL) & Take Profit (TP) targets
   - Catalysts & Earnings dates
2. **Live Market Price Tracking**: Query current live prices in USD and EUR using `sc broker quote` or web searches.
3. **Entry Distance & Status Classification**:
   - 🟢 **INSIDE ENTRY ZONE:** Price is currently within the recommended buy zone.
   - 🟢 **NEAR ENTRY (<4%):** Approaching trigger level.
   - 🟡 **PULLBACK WATCH (4-10%):** Waiting for healthy pullback.
   - 🔴 **EXTENDED (>10%):** Chasing not recommended.
4. **Automated Alert Setup**:
   - **Entry Alerts**: Convert entry target zones to EUR and configure buy zone price alerts via `sc broker price-alerts add --isin <ISIN> --price <PRICE>`.
   - **Holding Profit Alerts (+5% Up Rule)**: For all active holdings in the portfolio, calculate the +5% profit target (`buy_price * 1.05`) and set upside take-profit price alerts.

---

## Step-by-Step Workflow

### Step 1: Extract Watchlist Data
When a user provides a URL (such as Papermark or a PDF):
- Use `browser_subagent` or `read_url_content` to read every slide/page.
- Parse out all stocks, entry levels, targets, and notes.

### Step 2: Query Live Prices
- Retrieve current quotes using:
  ```bash
  sc broker search <TICKER> --json
  sc broker quote --isin <ISIN> --json
  ```
- Or run the helper script:
  ```bash
  python3 .agents/skills/watchlist-analyst/scripts/analyze_watchlist.py --json-input '<JSON_DATA>'
  ```

### Step 3: Present Live Comparison Table
Format the results into a clear Markdown table:

| Ticker | Company | Watchlist Price | **Current Price (Today)** | Target Entry Zone | Stop Loss | Price Target | Status & Distance |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |

### Step 4: Offer or Set Price Alerts
- Provide recommended EUR alert levels.
- If requested, set alerts via Scalable CLI:
  ```bash
  sc broker price-alerts add --isin <ISIN> --price <EUR_PRICE>
  ```
