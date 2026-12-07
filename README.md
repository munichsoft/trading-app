# 🚀 Scalable Capital Agentic Investment & Portfolio Suite

A powerful, AI-driven investment analysis, portfolio tracking, and trade intelligence system powered by **Antigravity (Gemini)** and the **Scalable Capital CLI (`sc`)**.

---

## 🔒 Safety & Read-Only Policy (STRICT ENFORCEMENT)

> [!CAUTION]
> **NO AUTOMATED TRADE EXECUTION**: Under no circumstances does this agent place buy/sell orders, execute live trades, or perform financial transfers.
> 
> * All operations are strictly **read-only** (`sc login --local-read-only`).
> * The agent is exclusively an **intelligence and analytics companion**.
> * All trade executions remain 100% manual in your Scalable Capital app or web portal.

---

## 📦 Your Complete Investment Skill Suite (9 Skills)

This workspace includes **9 modular, specialized skills** located in [`.agents/skills/`](.agents/skills/):

| # | Skill Name | Directory Path | Core Capabilities & Triggers |
| :-: | :--- | :--- | :--- |
| **1** | **Watchlist & Trade Entry Analyst** | [`.agents/skills/watchlist-analyst/`](.agents/skills/watchlist-analyst/SKILL.md) | Ingests PDF/Papermark/DocSend links, extracts buy entry zones, compares live prices (EUR/USD), calculates % distance to entry, and prepares passive price alerts. |
| **2** | **Scalable Portfolio & +5% Target Tracker** | [`.agents/skills/scalable-portfolio/`](.agents/skills/scalable-portfolio/SKILL.md) | Queries live net worth, cash/overnight balances, buying power, asset allocations, timeframe returns, unrealized FIFO P&L, and automatically tracks +5% upside targets (`fifo_price * 1.05`). |
| **3** | **Earnings & Catalyst Radar** | [`.agents/skills/earnings-catalyst-radar/`](.agents/skills/earnings-catalyst-radar/SKILL.md) | Exports active portfolio holdings (`check_earnings.py`) and cross-references quarterly earnings report dates, FOMC meetings, CPI releases, and event volatility risks. |
| **4** | **Interactive Web Dashboard** | [`.agents/skills/interactive-web-dashboard/`](.agents/skills/interactive-web-dashboard/SKILL.md) | Generates an interactive local HTML5 visual dashboard (`portfolio_dashboard.html`) with allocation bars, holdings P&L, +5% targets, and active price-alert radar. |
| **5** | **Stock Comparator & Screener** | [`.agents/skills/stock-comparator-screener/`](.agents/skills/stock-comparator-screener/SKILL.md) | Pulls side-by-side `sc` quotes (`compare_stocks.py`) and 1-year `sc broker chart` SMA-50/SMA-200 technical trends (`technical_indicators.py`), paired with fundamental screening (Forward P/E, PEG, FCF, Wall St targets). |
| **6** | **SEC Filings Deep-Dive** | [`.agents/skills/sec-filings-summarizer/`](.agents/skills/sec-filings-summarizer/SKILL.md) | Resolves SEC EDGAR CIK/submissions feeds (`fetch_filing.py`) and summarizes 10-Q Quarterly, 10-K Annual, 8-K, and Form 4 filings with Bull/Bear catalysts. |
| **7** | **Pre-Market News Brief** | [`.agents/skills/pre-market-news-brief/`](.agents/skills/pre-market-news-brief/SKILL.md) | Pulls security-specific news feeds (`sc broker security-news` via `fetch_news.py`), analyst rating upgrades/downgrades, and sentiment briefs. |
| **8** | **Price Alert Manager** | [`.agents/skills/price-alert-manager/`](.agents/skills/price-alert-manager/SKILL.md) | Manages price alerts (`manage_alerts.py`), real-time USD↔EUR auto-conversions, batch portfolio +5% take-profit target sync, and cleanup of triggered alerts. |
| **9** | **TradingAgents Multi-Agent Research & Consensus** | [`.agents/skills/tradingagents-analyst/`](.agents/skills/tradingagents-analyst/SKILL.md) | Multi-agent dialectic debate (Bull vs. Bear + Risk committee), technical indicators (RSI, SMA-50), crowd sentiment, and holding audits powered by `TauricResearch/TradingAgents` (`v0.4.0`/`v0.4.1`), plus `$0` `--metrics-only` mode. |

---

## 🛠️ Quick Start Guide

### 1. Clone & Prerequisites
Clone with submodules (so `vendor/tradingagents` is populated), then authenticate with the Scalable Capital CLI (`sc` `v1.0.0`) in read-only mode:
```bash
git clone --recurse-submodules https://github.com/munichsoft/trading-app.git
cd trading-app
sc login --local-read-only
```
If you cloned without `--recurse-submodules`, or need to build `vendor/tradingagents/.venv`:
```bash
git submodule update --init --recursive
(cd vendor/tradingagents && uv sync)
```

### 2. Environment Configuration (For Full TradingAgents LLM Debates)
The 8 Scalable Capital / SEC helper scripts run directly on Python 3.12 standard library (`python3`). The `tradingagents-analyst` skill requires `vendor/tradingagents/.venv/bin/python` and an LLM provider key in `.env`:
```bash
cp .env.example .env
# Add GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, or DEEPSEEK_API_KEY (plus optional FRED_API_KEY)
```
> [!NOTE]
> If no LLM API key is configured, `run_analysis.py` automatically falls back to `--metrics-only` (`yfinance` valuation + RSI/SMA-50 snapshot at **$0.00** token cost).

### 3. Launch Local Visual Dashboard
Generate and open your local portfolio dashboard:
```bash
python3 .agents/skills/interactive-web-dashboard/scripts/generate_dashboard.py
open portfolio_dashboard.html
```

### 4. Launch Multi-User "Trading GPT" Web App (`apps/api` + `apps/web`)
Start the FastAPI backend (handles Gemini tool-calling, TradingAgents, and per-user Scalable MCP OAuth 2.0 + PKCE) and Next.js frontend:
```bash
# Terminal 1: FastAPI backend (port 8000)
cd apps/api
.venv/bin/uvicorn trading_gpt.main:app --reload --port 8000

# Terminal 2: Next.js frontend (port 3000)
cd apps/web
npm run dev
```
Open `http://localhost:3000`:
* Public market research (`yfinance` metrics, stock comparisons, SEC EDGAR filings, watchlist checks, and **Deep Debate** mode) works immediately using your server `.env` `GEMINI_API_KEY`.
* Click **Connect Scalable Capital** in the top bar to authenticate your own Scalable Capital account via OAuth 2.0 + 2FA against `https://mcp.scalable.capital/mcp` (requires enabling **Profile → Security → Agentic Investing** in Scalable Capital).
* Order execution, trades, and money transfers remain hard-blocked in the backend; price alert and watchlist MCP tools are enabled.

### 5. Script CLI Quick Reference
```bash
# Portfolio overview, cash breakdown & +5% targets
python3 .agents/skills/scalable-portfolio/scripts/portfolio_summary.py

# Watchlist comparison against live EUR/USD quotes
python3 .agents/skills/watchlist-analyst/scripts/analyze_watchlist.py --json-input path/to/watchlist.json

# Price alerts (list, add in USD/EUR, sync +5% targets, clean inactive)
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --list
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --add AVGO --price 340 --usd
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --sync-portfolio-tp
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --clean-inactive

# Stock quotes & 1y SMA-50 / SMA-200 technical screener
python3 .agents/skills/stock-comparator-screener/scripts/compare_stocks.py NVDA AVGO MRVL AMD
python3 .agents/skills/stock-comparator-screener/scripts/technical_indicators.py

# Holdings export for earnings check, pre-market news & SEC EDGAR CIK lookup
python3 .agents/skills/earnings-catalyst-radar/scripts/check_earnings.py
python3 .agents/skills/pre-market-news-brief/scripts/fetch_news.py
python3 .agents/skills/sec-filings-summarizer/scripts/fetch_filing.py NVDA

# TradingAgents multi-agent debate or $0 metrics-only snapshot
vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py AVGO --rounds 1
vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py GOOGL --metrics-only --json
```

---

## 💬 Example Natural Language Prompts (for all 9 Skills)

You can ask Gemini any of the following directly in the chat:

### 1. 📋 Watchlist & Trade Entry Tracking (`watchlist-analyst`)
* *"Analyze this watchlist link: https://www.papermark.com/view/..."*
* *"Which stocks from the Capital Club watchlist are currently inside their entry zone today?"*
* *"Calculate the distance to entry for Rocket Lab (RKLB) and ServiceNow (NOW)."*
* *"Set Scalable price alerts for all watchlist stocks within 4% of their buy zone."*

### 2. 📊 Portfolio & +5% Profit Target Tracking (`scalable-portfolio`)
* *"Show me an overview of my portfolio valuation, crypto, and cash balances."*
* *"List all my current stock holdings with FIFO buy price, current quote, and unrealized return."*
* *"Which of my holdings have already hit their +5% profit target?"*
* *"Show my timeframe returns and transaction history from Scalable Capital."*

### 3. 📅 Earnings & Catalyst Radar (`earnings-catalyst-radar`)
* *"Show me all upcoming earnings dates for my portfolio holdings over the next 30 days."*
* *"What is the earnings date for Marvell Technology and Broadcom?"*
* *"Are any of my active stock positions reporting quarterly numbers this week?"*

### 4. 🌐 Interactive Web Dashboard (`interactive-web-dashboard`)
* *"Generate and open my portfolio dashboard in the browser."*
* *"Update the visual HTML dashboard with today's live stock prices and +5% targets."*

### 5. 🔍 Stock Comparator & Screener (`stock-comparator-screener`)
* *"Compare Broadcom (AVGO) vs. Marvell Technology (MRVL) on Forward P/E, growth, and margins."*
* *"Compare AMD vs. Nvidia vs. Micron fundamentals and Wall Street price targets."*
* *"Show me a side-by-side comparison of Cloudflare (NET) vs. Datadog (DDOG)."*

### 6. 📑 SEC Filings & Earnings Deep-Dive (`sec-filings-summarizer`)
* *"Summarize the latest 10-Q filing and segment revenue breakdown for Meta Platforms."*
* *"Extract AI backlog commitments and management guidance from Nvidia's latest SEC filing."*
* *"Show me the top 3 Bull and Bear takeaways from Palantir's latest 10-K report."*

### 7. 📰 Pre-Market News Brief (`pre-market-news-brief`)
* *"Give me a pre-market news briefing for my active stock holdings today."*
* *"Were there any analyst upgrades or price target revisions for Alphabet or Broadcom?"*
* *"Summarize breaking overnight headlines for the semiconductor sector."*

### 8. 🔔 Price Alert Manager (`price-alert-manager`)
* *"Set a price alert for Broadcom at €290."*
* *"Sync all my portfolio holdings with +5% take-profit alerts."*
* *"Show all my active Scalable Capital price alerts."*

### 9. 🧠 TradingAgents Consensus & Holding Audits (`tradingagents-analyst`)
* *"Audit my Broadcom (AVGO) position with a multi-agent Bull vs. Bear debate."*
* *"Run a TradingAgents consensus research report on Rocket Lab (RKLB)."*
* *"What is the 14-day RSI and 50-day SMA technical state for Alphabet (GOOGL)?"*

---

## 🧠 TradingAgents Multi-Agent Engine: Practical Guide & Workflows

TradingAgents simulates an institutional research desk by deploying **12 specialized LangGraph agent nodes** across four stages:
* **Analyst Team (4)**: Market/Technical, Social Sentiment, News/Macro, and Fundamentals Analysts.
* **Research Team (3)**: Bullish Researcher, Bearish Researcher, and Research Manager.
* **Execution Strategy (1)**: Trader Agent.
* **Risk & Portfolio Committee (4)**: Aggressive, Conservative, and Neutral Risk Debators, plus the Portfolio Manager.

> [!IMPORTANT]
> **Zero Automated Execution Guarantee**: TradingAgents generates research reports, valuation signals, and conviction ratings only. It has **no broker credentials** and **cannot execute orders**. Every buy or sell decision is made manually by you in your Scalable Capital app.

### 🎯 4 Practical Real-World Workflows

#### Workflow 1: Pre-Buy Due Diligence on Watchlist Stocks
**Scenario**: You find an exciting stock idea from a watchlist PDF (e.g. Rocket Lab `RKLB` or ServiceNow `NOW`). Before setting a price alert or buying, you want to stress-test the thesis to avoid value traps.
* **Chat Prompt**:
  > *"Before I set a buy alert for Rocket Lab (RKLB), run a TradingAgents Bull vs. Bear debate to identify its biggest downside risks and technical momentum."*
* **Terminal Command**:
  ```bash
  vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py RKLB --rounds 1
  ```
* **What you get**:
  * Full multi-agent state log persisted under `~/.tradingagents/logs/` (Bull thesis, Bear counter-thesis, Trader plan, and Risk committee debate).
  * 5-tier consensus rating (**Buy / Overweight / Hold / Underweight / Sell**, or **REVIEW** if unparseable).
  * *(Or run with `--metrics-only` / no `.env` key for a `$0` `yfinance` RSI, 50-day SMA, and Wall St target snapshot.)*

---

#### Workflow 2: Health Check / "Hold vs. Sell" Audit on Active Holdings
**Scenario**: One of your Scalable Capital holdings is in the red (e.g., Broadcom `AVGO` or Coherent `COHR`). You want to know whether the long-term thesis is intact or if you should cut losses.
* **Chat Prompt**:
  > *"Audit my Broadcom position: run a multi-agent debate to check if fundamentals are broken or if it is currently in an oversold dip."*
* **Terminal Command**:
  ```bash
  # Full LLM multi-agent audit (requires API key in .env)
  vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py AVGO

  # Or quantitative snapshot only (--metrics-only, $0 token cost)
  vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py AVGO --metrics-only
  ```
* **Example `--metrics-only` Output**:
  ```text
  === Market & Technical Overview: Broadcom Inc. (AVGO) ===
  Current Price: USD 349.93
  Forward P/E: 18.11x
  PEG Ratio: 0.42
  14-Day RSI: 26.09
  50-Day SMA: USD 383.94
  Wall St Target: USD 525.97 (Rec: STRONG_BUY)
  ```
* **Takeaway**: Pairing the quantitative snapshot (e.g., oversold RSI `< 30`) with the full multi-agent Bull vs. Bear report clarifies whether a drop is technical dislocation or structural breakdown.

---

#### Workflow 3: Instant Technical & Valuation Snapshot (Zero LLM Token Cost)
**Scenario**: You want instant mathematical indicators (RSI, 50 SMA, Forward P/E, Wall St consensus targets) without waiting for LLM debate rounds or using any API credits.
* **Chat Prompt**:
  > *"Show me the RSI, 50-day moving average, and forward valuation for Alphabet (GOOGL)."*
* **Terminal Command**:
  ```bash
  vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py GOOGL --metrics-only
  ```
* **Execution Time**: ~1.5 seconds (add `--json` for structured JSON output). Token Cost: **$0.00**.

---

#### Workflow 4: Connecting TradingAgents Conviction to Scalable Price Alerts
**Scenario**: TradingAgents identifies a high-conviction support level for a stock you want to accumulate. You want to set a passive price alert in Scalable Capital so you are notified if it dips there.
* **Chat Prompt**:
  > *"Based on the TradingAgents analysis for Broadcom, convert the support target of $340 to EUR and set a Scalable Capital price alert for me."*
* **What happens**:
  1. Using `manage_alerts.py` (or live USD→EUR FX), `$340` is converted to EUR:
     ```bash
     python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --add AVGO --price 340 --usd
     ```
  2. Under the hood, this invokes the `sc` CLI (`sc broker price-alerts add --isin US11135F1012 --price <EUR_PRICE> --json`), and Scalable Capital automatically assigns the `UP` or `DOWN` trigger direction relative to the live quote.
  3. You get a push notification on your phone when the price hits your target!

---

## 📁 File Structure

```text
trading-app/
├── README.md                                        # Complete documentation & quickstart
├── AGENTS.md                                        # Master Agent persona & safety rules
├── .env.example                                     # API keys template for TradingAgents
├── .gitignore                                       # Ignores .env, venvs, local dashboard & scratch
├── .gitmodules                                      # Submodule config for vendor/tradingagents
├── apps/
│   ├── api/                                         # FastAPI backend (Scalable MCP OAuth, Gemini router, TradingAgents)
│   └── web/                                         # Next.js App Router Trading GPT chat UI (TypeScript strict)
├── portfolio_dashboard.html                         # Generated local dashboard (gitignored)
├── scratch/                                         # Local working data & ad-hoc scripts (gitignored)
├── vendor/
│   └── tradingagents/                               # Git submodule -> TauricResearch/TradingAgents (v0.4.0/v0.4.1)
└── .agents/
    └── skills/
        ├── watchlist-analyst/                       # Watchlist & Trade entry parser
        │   ├── SKILL.md
        │   └── scripts/analyze_watchlist.py
        ├── scalable-portfolio/                      # Portfolio metrics & +5% target tracker
        │   ├── SKILL.md
        │   └── scripts/portfolio_summary.py
        ├── earnings-catalyst-radar/                 # Earnings calendar & catalyst radar
        │   ├── SKILL.md
        │   └── scripts/check_earnings.py
        ├── interactive-web-dashboard/               # Visual HTML5 dashboard generator
        │   ├── SKILL.md
        │   └── scripts/generate_dashboard.py
        ├── stock-comparator-screener/               # Peer screener & 1y SMA-50/200 analyzer
        │   ├── SKILL.md
        │   └── scripts/
        │       ├── compare_stocks.py
        │       └── technical_indicators.py
        ├── sec-filings-summarizer/                  # SEC 10-Q/10-K filing summarizer
        │   ├── SKILL.md
        │   └── scripts/fetch_filing.py
        ├── pre-market-news-brief/                   # Security news & analyst brief
        │   ├── SKILL.md
        │   └── scripts/fetch_news.py
        ├── price-alert-manager/                     # Scalable Capital price alert manager
        │   ├── SKILL.md
        │   └── scripts/manage_alerts.py
        └── tradingagents-analyst/                   # Multi-agent debate & consensus engine
            ├── SKILL.md
            └── scripts/run_analysis.py
```

