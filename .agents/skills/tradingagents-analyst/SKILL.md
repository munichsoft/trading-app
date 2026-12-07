---
name: tradingagents-analyst
description: >-
  Use this skill whenever the user asks to run multi-agent financial analysis, 
  Bull vs. Bear adversarial debates, stock holding health audits, or consensus trade 
  conviction ratings using the integrated TradingAgents framework.
---

# TradingAgents Multi-Agent Research & Consensus Skill

> [!CAUTION]
> **READ-ONLY / DECISION INTELLIGENCE**: This skill provides multi-agent research, risk scoring, and thesis validation. Under no circumstances does it execute orders or live trades on Scalable Capital. All trade execution is 100% manual.

## Core Capabilities
1. **Multi-Agent Dialectic Debate (Bull vs. Bear)**:
   - Evaluates long arguments against bear counter-theses to eliminate bias.
   - Pokes holes in hype cycles and identifies non-obvious risks.
2. **Comprehensive Analyst Team Synthesis**:
   - **Fundamentals**: Forward P/E, PEG, gross margins, free cash flow conversion.
   - **Technicals**: 14-day RSI (momentum/oversold), 50/200-day Moving Averages (`stockstats`).
   - **Market & News**: Breaking headlines and macroeconomic drivers.
   - **Crowd Sentiment**: Retail sentiment from StockTwits and Reddit.
3. **Holding Health Audits**:
   - Deep-dives into current Scalable Capital holdings (e.g. Broadcom, Alphabet, Coherent) to check whether investment theses remain intact.
4. **Integration with Price Alerts**:
   - Recommends explicit support entry zones and stop levels that can be passed directly to `price-alert-manager` on Scalable Capital.

## Workflow Instructions
1. Run the analysis script on any ticker:
   ```bash
   vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py TICKER
   ```
2. For quick technical and fundamental data without running the full LLM graph:
   ```bash
   vendor/tradingagents/.venv/bin/python .agents/skills/tradingagents-analyst/scripts/run_analysis.py TICKER --metrics-only
   ```
3. When an LLM API key is configured in `.env` (`GEMINI_API_KEY` or `OPENAI_API_KEY`), the full 7-agent LangGraph workflow executes.
4. Present findings in a structured Markdown table:
   - **Bull Thesis & Key Catalysts**
   - **Bear Counter-Thesis & Vulnerabilities**
   - **Technical State (RSI, 50-day SMA)**
   - **Consensus Verdict & Conviction Score**
