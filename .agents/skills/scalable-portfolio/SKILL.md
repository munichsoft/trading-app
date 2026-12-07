---
name: scalable-portfolio
description: >-
  Use this skill whenever the user asks to inspect their Scalable Capital portfolio, check current 
  stock/ETF/crypto holdings, calculate unrealized or realized FIFO returns, review cash balances, 
  or check the +5% profit targets for active positions.
---

# Scalable Capital Portfolio & Holdings Skill

> [!CAUTION]
> **STRICT READ-ONLY SAFETY**: This skill operates exclusively in read-only mode (`--local-read-only`). The agent must NEVER execute live trades, create buy/sell orders, or initiate money transfers.

## Core Capabilities
1. **Real-Time Valuation & Asset Allocation**:
   - Total Net Worth (Securities + Crypto + Cash).
   - Weightings across Equities, Core ETFs, Commodities/ETC, and Crypto.
2. **Holdings & FIFO Performance**:
   - Computes purchase cost basis (FIFO), current valuation, unrealized profit/loss (€ and %).
3. **+5% Take-Profit Target Tracker**:
   - Calculates +5% upside target (`fifo_price * 1.05`) for every active position and monitors which positions have reached or are approaching this mark.
4. **Cash & Liquidity Diagnostics**:
   - Broker buying power, overnight interest yield, and reserved tax buffers.

---

## Workflow Instructions

### Step 1: Query Portfolio Metrics
Run the helper script or native CLI commands:
```bash
python3 .agents/skills/scalable-portfolio/scripts/portfolio_summary.py
```
Or directly:
```bash
sc broker overview --json
sc broker cash-breakdown --json
sc broker holdings --json
sc overnight --json
```

### Step 2: Present Structured Markdown Report
Always present clear, formatted tables categorized into:
- **Portfolio Summary & Liquidity**
- **Holdings Table with FIFO Cost, Current Quote, and Unrealized P&L**
- **+5% Profit Alert Table**
