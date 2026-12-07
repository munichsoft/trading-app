#!/usr/bin/env python3
import os
import sys
import json
import argparse
import subprocess
import urllib.request
from typing import Dict, Any, List, Optional

# Ensure user binary paths are available
os.environ["PATH"] = f"/Users/mehul/.local/bin:/opt/homebrew/bin:/usr/local/bin:{os.environ.get('PATH', '')}"

def get_json(cmd: List[str]) -> Dict[str, Any]:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.stdout.strip():
            try:
                return json.loads(res.stdout)
            except Exception:
                pass
    except Exception:
        pass
    return {}

def run_cmd(cmd: List[str]) -> bool:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return res.returncode == 0
    except Exception:
        return False

def get_usd_eur_rate() -> float:
    """Fetch live USD to EUR exchange rate."""
    url = "https://open.er-api.com/v6/latest/USD"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            return float(data.get("rates", {}).get("EUR", 0.858))
    except Exception:
        return 0.858  # Robust fallback rate

TICKER_MAP = {
    "NVDA": "US67066G1040",
    "NVIDIA": "US67066G1040",
    "META": "US30303M1027",
    "FB": "US30303M1027",
    "GOOG": "US02079K1079",
    "GOOGL": "US02079K3059",
    "GOOGLE": "US02079K3059",
    "ALPHABET": "US02079K3059",
    "IREN": "AU0000185993",
    "IRIS": "AU0000185993",
    "IRIS ENERGY": "AU0000185993",
    "BE": "US0937121079",
    "BLOOM": "US0937121079",
    "BLOOM ENERGY": "US0937121079",
    "AAPL": "US0378331005",
    "APPLE": "US0378331005",
    "MSFT": "US5949181045",
    "MICROSOFT": "US5949181045",
    "AMZN": "US0231351067",
    "AMAZON": "US0231351067",
    "TSLA": "US88160R1014",
    "TESLA": "US88160R1014",
    "MU": "US5951121038",
    "MICRON": "US5951121038",
    "MRVL": "US5738741041",
    "MARVELL": "US5738741041",
    "AVGO": "US11135F1012",
    "BROADCOM": "US11135F1012",
    "AMD": "US0079031078",
    "GEV": "US36828A1016",
    "GE VERNOVA": "US36828A1016",
    "SOFI": "US83406F1021",
    "SOFI TECH": "US83406F1021",
    "SOFI TECHNOLOGIES": "US83406F1021",
    "GLW": "US2193501051",
    "CORNING": "US2193501051",
    "RKLB": "US7731211089",
    "ROCKET LAB": "US7731211089",
    "ROCKET LABS": "US7731211089"
}

def resolve_isin(identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve ticker or name to ISIN and security info."""
    clean_id = identifier.strip().upper()
    
    # Check fast ticker map
    if clean_id in TICKER_MAP:
        isin = TICKER_MAP[clean_id]
        q_data = get_json(["sc", "broker", "quote", "--isin", isin, "--json"])
        res = q_data.get("data", {}).get("result", {})
        return {
            "isin": isin,
            "name": res.get("name", identifier),
            "price": res.get("quote_mid_price", 0.0)
        }

    if len(clean_id) == 12 and clean_id[:2].isalpha() and clean_id[2:].isalnum():
        # Already an ISIN
        q_data = get_json(["sc", "broker", "quote", "--isin", clean_id, "--json"])
        res = q_data.get("data", {}).get("result", {})
        if res:
            return {"isin": clean_id, "name": res.get("name", identifier), "price": res.get("quote_mid_price", 0.0)}
    
    # Search via broker
    s_data = get_json(["sc", "broker", "search", identifier, "--json"])
    items = s_data.get("data", {}).get("result", {}).get("items", [])
    if items:
        # Filter out CDRs, certificates, and warrants if regular stock exists
        stocks = [it for it in items if it.get("security_type") in ("STOCK", "ETF") and "CDR" not in it.get("name", "")]
        best = stocks[0] if stocks else items[0]
        return {
            "isin": best.get("isin"),
            "name": best.get("name"),
            "price": best.get("quote_mid_price", 0.0)
        }
    return None

def list_alerts() -> List[Dict[str, Any]]:
    """List all configured price alerts with details."""
    data = get_json(["sc", "broker", "price-alerts", "--json"])
    items = data.get("data", {}).get("result", {}).get("items", [])
    rate = get_usd_eur_rate()
    
    formatted = []
    for it in items:
        price_eur = it.get("price", 0.0)
        price_usd = round(price_eur / rate, 2) if rate > 0 else 0.0
        formatted.append({
            "alert_id": it.get("alert_id"),
            "name": it.get("name"),
            "isin": it.get("isin"),
            "price_eur": price_eur,
            "price_usd": price_usd,
            "direction": it.get("direction"),
            "is_active": it.get("is_active"),
            "triggered_at": it.get("triggered_timestamp_utc")
        })
    return formatted

def add_alert(identifier: str, target_price: float, is_usd: bool = False) -> Dict[str, Any]:
    """Add a price alert with automatic USD -> EUR conversion if required."""
    sec = resolve_isin(identifier)
    if not sec:
        return {"ok": False, "error": f"Could not resolve instrument '{identifier}'"}
    
    isin = sec["isin"]
    name = sec["name"]
    
    final_eur_price = target_price
    if is_usd:
        rate = get_usd_eur_rate()
        converted = target_price * rate
        final_eur_price = round(converted, 2)
            
    cmd = ["sc", "broker", "price-alerts", "add", "--isin", isin, "--price", str(final_eur_price), "--json"]
    res = get_json(cmd)
    
    if res.get("ok"):
        return {
            "ok": True,
            "name": name,
            "isin": isin,
            "price_eur": final_eur_price,
            "price_usd": target_price if is_usd else None,
            "message": f"Alert successfully created for {name} ({isin}) at €{final_eur_price}" + (f" (${target_price} USD)" if is_usd else "")
        }
    else:
        err = res.get("error", {}).get("message", "Unknown error")
        return {"ok": False, "error": err}

def clean_inactive_alerts() -> Dict[str, Any]:
    """Remove all triggered and inactive price alerts."""
    data = get_json(["sc", "broker", "price-alerts", "--json"])
    items = data.get("data", {}).get("result", {}).get("items", [])
    
    removed = []
    failed = []
    for it in items:
        if not it.get("is_active"):
            a_id = it.get("alert_id")
            name = it.get("name")
            if run_cmd(["sc", "broker", "price-alerts", "remove", "--alert-id", a_id, "--json"]):
                removed.append({"alert_id": a_id, "name": name, "price": it.get("price")})
            else:
                failed.append(a_id)
                
    return {"ok": True, "removed_count": len(removed), "removed_alerts": removed, "failed": failed}

def sync_portfolio_take_profit() -> Dict[str, Any]:
    """Sync +5% take-profit target alerts for all active portfolio positions."""
    holdings_data = get_json(["sc", "broker", "holdings", "--json"])
    items = holdings_data.get("data", {}).get("result", {}).get("items", [])
    
    created = []
    skipped = []
    for h in items:
        fifo = h.get("fifo_price") or 0.0
        isin = h.get("isin")
        name = h.get("name")
        qty = h.get("quantity") or 0.0
        
        if qty <= 0 or fifo <= 0:
            continue
            
        tp_target = round(fifo * 1.05, 2)
        # Scalable prices round to integer if high or clean decimals
        alert_price = round(tp_target) if tp_target >= 10 else tp_target
        
        res = add_alert(isin, alert_price, is_usd=False)
        if res.get("ok"):
            created.append({"name": name, "isin": isin, "target_price_eur": alert_price})
        else:
            skipped.append({"name": name, "error": res.get("error")})
            
    return {"ok": True, "created": created, "skipped": skipped}

def main():
    parser = argparse.ArgumentParser(description="Scalable Capital Price Alert Manager")
    parser.add_argument("--list", action="store_true", help="List all price alerts")
    parser.add_argument("--add", help="Security ticker or ISIN to add alert for")
    parser.add_argument("--price", type=float, help="Target alert price")
    parser.add_argument("--usd", action="store_true", help="Flag indicating price is in USD")
    parser.add_argument("--clean-inactive", action="store_true", help="Delete all triggered/inactive alerts")
    parser.add_argument("--sync-portfolio-tp", action="store_true", help="Sync +5%% Take-Profit alerts for portfolio holdings")
    
    args = parser.parse_args()
    
    if args.list:
        alerts = list_alerts()
        print(json.dumps(alerts, indent=2))
    elif args.clean_inactive:
        res = clean_inactive_alerts()
        print(json.dumps(res, indent=2))
    elif args.sync_portfolio_tp:
        res = sync_portfolio_take_profit()
        print(json.dumps(res, indent=2))
    elif args.add and args.price:
        res = add_alert(args.add, args.price, is_usd=args.usd)
        print(json.dumps(res, indent=2))
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
