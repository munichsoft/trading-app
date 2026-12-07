---
name: earnings-catalyst-radar
description: >-
  Use this skill whenever the user asks about upcoming earnings reports, quarterly results dates, 
  macroeconomic catalysts (FOMC, CPI), or volatility risks for their portfolio holdings or watchlist stocks.
---

# Earnings & Catalyst Radar Skill

> [!CAUTION]
> **READ-ONLY / INFORMATIONAL**: This skill provides event intelligence only. It never executes orders or trades.

## Core Capabilities
1. **Earnings Calendar Tracking**: Identifies upcoming earnings dates (before-market-open BMO or after-market-close AMC) for all held assets and watchlist stocks.
2. **Event Risk Flagging**: Highlights positions with earnings approaching within the next 7 days to evaluate volatility risk.
3. **Macro Catalyst Monitoring**: Tracks key macroeconomic dates (Federal Reserve FOMC rate decisions, US CPI, Non-Farm Payrolls).

## Workflow Instructions
1. Query active holdings using `python3 .agents/skills/earnings-catalyst-radar/scripts/check_earnings.py`.
2. Cross-reference with market calendars and earnings databases.
3. Present a sorted calendar timeline:
   | Date / Timing | Ticker & Company | Current Holding / Watchlist | Expected Catalyst | Implied Volatility / Notes |
