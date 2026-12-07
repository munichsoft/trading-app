---
name: price-alert-manager
description: >-
  Use this skill whenever the user asks to view, create, update, convert, or clean up price alerts 
  on Scalable Capital, including USD to EUR automatic conversions, +5% take-profit target alerts, 
  and batch alert management.
---

# Price Alert Manager Skill

> [!CAUTION]
> **SAFETY NOTICE**: This skill only configures and manages non-executing price notifications (price alerts) in Scalable Capital. It never places trades, submits orders, or executes financial transactions.

## Core Capabilities
1. **USD ↔ EUR Auto-Conversion**:
   - Supports natural prompt requests in USD (e.g. *"Set alert for NVDA at $180"*, *"Alert MU at $900"*).
   - Fetches the real-time USD/EUR exchange rate and converts the target price to the required EUR integer/decimal before sending to the broker.
2. **List & Monitor Price Alerts**:
   - Lists all configured alerts with live quote comparisons, % distance to trigger, trigger direction (UP/DOWN), and active status.
3. **+5% Take-Profit Target Sync**:
   - Automatically inspects current active stock & ETF holdings, computes `FIFO Buy Price * 1.05`, and sets upside take-profit notifications.
4. **Triggered Alert Cleanup**:
   - Cleans up old, triggered, or inactive alerts to keep the alert list uncluttered.

---

## Quick Reference CLI Commands

```bash
# List all active and inactive alerts
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --list

# Add an alert in USD (auto-converted to EUR)
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --add "MU" --price 900 --usd

# Add an alert directly in EUR
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --add "US5951121038" --price 772

# Remove all inactive / triggered alerts
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --clean-inactive

# Automatically create +5% Take-Profit alerts for all portfolio holdings
python3 .agents/skills/price-alert-manager/scripts/manage_alerts.py --sync-portfolio-tp
```

---

## Example Natural Language Triggers
* *"Show all my active price alerts."*
* *"Create an alert for Apple at $240 and Tesla at $220."*
* *"Set a +5% take-profit alert for all my current portfolio positions."*
* *"Delete all triggered alerts."*
* *"What is the distance to trigger for my Micron and Nvidia alerts?"*
