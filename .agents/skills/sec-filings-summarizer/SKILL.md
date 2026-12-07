---
name: sec-filings-summarizer
description: >-
  Use this skill whenever the user asks to analyze, summarize, or extract key insights from a company's 
  SEC filings (10-K Annual Reports, 10-Q Quarterly Reports, 8-K Material Events, Form 4 Insider Trades).
---

# SEC Filings & Earnings Report Deep-Dive Skill

> [!CAUTION]
> **RESEARCH & EXTRACTION ONLY**: This skill parses public SEC regulatory documents. It does not execute trades.

## Core Capabilities
1. **10-Q / 10-K Section Analysis**:
   - **Management Discussion & Analysis (MD&A)**: Extract revenue drivers, customer backlog commitments, and supply chain constraints.
   - **Segment Performance**: Dissect revenue by business division (e.g. Data Center, Gaming, Automotive, Cloud).
   - **Balance Sheet Health**: Current cash reserves, debt maturity schedule, and share repurchase execution.
2. **8-K Breaking Disclosures**:
   - Executive leadership changes, M&A announcements, and major contract wins.
3. **Form 4 Insider Transactions**:
   - Track CEO/CFO insider buying and selling trends.

## Workflow Instructions
1. Query filing metadata with `python3 .agents/skills/sec-filings-summarizer/scripts/fetch_filing.py TICKER`.
2. Extract the filing content and synthesize into:
   - **Executive Summary** (1 paragraph)
   - **Segment Breakdown Table**
   - **Top 3 Bull Catalysts & Top 3 Risk Factors**
   - **Management Guidance vs Consensus Expectations**
