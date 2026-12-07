import sys
import json
import subprocess
from typing import Dict, Any, List

def get_json(cmd: List[str]) -> Dict[str, Any]:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except Exception:
        pass
    return {}

def analyze_portfolio_summary() -> Dict[str, Any]:
    """Fetch complete valuation, cash, performance, and holdings analysis."""
    overview = get_json(["sc", "broker", "overview", "--json"]).get("data", {}).get("result", {})
    cash = get_json(["sc", "broker", "cash-breakdown", "--json"]).get("data", {}).get("result", {})
    overnight = get_json(["sc", "overnight", "--json"]).get("data", {}).get("result", {})
    holdings_raw = get_json(["sc", "broker", "holdings", "--json"]).get("data", {}).get("result", {}).get("items", [])
    
    valuation = overview.get("valuation", {})
    performance = overview.get("performance", [])
    
    holdings = []
    for h in holdings_raw:
        fifo = h.get("fifo_price") or 0.0
        quote = h.get("quote_mid_price") or 0.0
        qty = h.get("quantity") or 0.0
        val = h.get("valuation") or 0.0
        cost = fifo * qty
        gain_abs = val - cost
        gain_pct = round(((quote - fifo) / fifo) * 100, 2) if fifo > 0 else 0.0
        p5_target = round(fifo * 1.05, 2)
        
        holdings.append({
            "name": h.get("name"),
            "isin": h.get("isin"),
            "type": h.get("security_type"),
            "quantity": qty,
            "fifo_price": fifo,
            "current_quote": quote,
            "valuation": val,
            "unrealized_pnl": round(gain_abs, 2),
            "return_pct": gain_pct,
            "target_5pct_price": p5_target,
            "reached_5pct": gain_pct >= 5.0
        })
        
    return {
        "valuation": valuation,
        "cash": {
            "broker_cash": cash.get("cash_balance", 0.0),
            "buying_power": cash.get("buying_power", 0.0),
            "overnight_balance": overnight.get("balance", 0.0),
            "interest_rate": overnight.get("interest_rate", 0.0)
        },
        "performance": {p.get("timeframe"): p.get("simpleAbsoluteReturn") for p in performance},
        "holdings": holdings
    }

if __name__ == "__main__":
    data = analyze_portfolio_summary()
    print(json.dumps(data, indent=2))
