---
name: interactive-web-dashboard
description: >-
  Use this skill whenever the user asks to view, generate, or open an interactive web dashboard 
  or visual HTML report for their Scalable Capital portfolio, asset allocation, and active holdings.
---

# Interactive Web Dashboard Skill

> [!CAUTION]
> **READ-ONLY / VISUALIZATION**: Generates local visual reports only. No order or trade capabilities.

## Core Capabilities
1. **Visual UI Generation**: Generates a self-contained, aesthetic HTML5 dashboard styled with glassmorphism, responsive cards, and live metrics.
2. **Local Browser Launch**: Allows opening the generated report locally in the default browser.
3. **Real-Time Data Injection**: Populates live metrics from Scalable Capital CLI (`sc broker overview`, `sc broker holdings`).

## Workflow Instructions
1. Run the dashboard generator script:
   ```bash
   python3 .agents/skills/interactive-web-dashboard/scripts/generate_dashboard.py
   ```
2. The dashboard will be created at `portfolio_dashboard.html`.
3. Provide the user with a clickable file link to open it: [`portfolio_dashboard.html`](file:///Users/mehul/Documents/Work/Workspace/ai/Trading/portfolio_dashboard.html).
