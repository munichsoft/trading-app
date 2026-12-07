---
name: pre-market-news-brief
description: >-
  Use this skill whenever the user asks for a daily market brief, breaking headlines, 
  analyst rating changes, price target revisions, or news sentiment summaries for their held stocks or watchlists.
---

# Pre-Market & Security News Brief Skill

> [!CAUTION]
> **NEWS INTELLIGENCE ONLY**: This skill curates and synthesizes market news. It does not place orders or trades.

## Core Capabilities
1. **Security-Specific News Gathering**: Queries Scalable Capital's native `sc broker security-news` feed for held assets.
2. **Analyst Upgrades / Downgrades & PT Adjustments**: Identifies new Wall Street ratings and price target revisions.
3. **Sentiment & Market Drivers Summary**: Filters noise to provide 3–5 bullet points on what matters today for the user's specific positions.

## Workflow Instructions
1. Query news feeds with `python3 .agents/skills/pre-market-news-brief/scripts/fetch_news.py`.
2. Synthesize breaking developments into an executive morning briefing:
   - **🔴/🟢 Market Sentiment Overview**
   - **Key Headlines by Ticker**
   - **Analyst Price Target Adjustments**
   - **Actionable Takeaways (No trades executed)**
