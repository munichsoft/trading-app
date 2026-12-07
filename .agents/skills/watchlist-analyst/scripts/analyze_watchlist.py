import sys
import json
import subprocess
import argparse
from typing import List, Dict, Any

def get_json(cmd: List[str]) -> Dict[str, Any]:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except Exception:
        pass
import urllib.request

def get_live_eur_usd_rate() -> float:
    """Fetch real-time EUR/USD exchange rate dynamically."""
    try:
        url = "https://open.er-api.com/v6/latest/EUR"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=3) as response:
            data = json.loads(response.read().decode())
            return float(data.get("rates", {}).get("USD", 1.085))
    except Exception:
        return 1.085

def analyze_watchlist(watchlist: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    watchlist expects a list of dicts:
    [
      {
        "ticker": "NVDA",
        "name": "Nvidia",
        "entry_usd": [194.0, 200.0],
        "sl_usd": None,
        "tp_usd": 234.0,
        "notes": "Hesitant before earnings"
      }
    ]
    """
    eur_usd = get_live_eur_usd_rate()
    results = []
    
    for item in watchlist:
        ticker = item.get("ticker", "").upper()
        # Search via Scalable CLI for exact security and ISIN
        search_res = get_json(["sc", "broker", "search", ticker, "--json"])
        items = search_res.get("data", {}).get("result", {}).get("items", [])
        
        isin = None
        quote_eur = None
        quote_usd = None
        sc_name = item.get("name", ticker)
        
        if items:
            top_match = items[0]
            isin = top_match.get("isin")
            sc_name = top_match.get("name", sc_name)
            
            quote_data = get_json(["sc", "broker", "quote", "--isin", isin, "--json"]).get("data", {}).get("result", {})
            quote_eur = quote_data.get("mid_price")
            if quote_eur:
                quote_usd = round(quote_eur * eur_usd, 2)
                
        # Calculate distance to entry
        entry_list = item.get("entry_usd", [])
        status = "Watching"
        distance_pct = None
        
        if quote_usd and entry_list:
            top_entry = max(entry_list)
            low_entry = min(entry_list)
            
            if quote_usd <= top_entry and quote_usd >= low_entry:
                status = "🟢 INSIDE ENTRY ZONE"
                distance_pct = 0.0
            elif quote_usd < low_entry:
                status = "🟢 BELOW ENTRY ZONE"
                distance_pct = round(((quote_usd - low_entry) / low_entry) * 100, 2)
            else:
                pct_above = round(((quote_usd - top_entry) / top_entry) * 100, 2)
                distance_pct = pct_above
                if pct_above <= 4.0:
                    status = "🟢 NEAR ENTRY (<4%)"
                elif pct_above <= 10.0:
                    status = "🟡 PULLBACK WATCH (<10%)"
                else:
                    status = "🔴 EXTENDED (>10%)"
                    
        results.append({
            "ticker": ticker,
            "name": item.get("name", sc_name),
            "isin": isin,
            "current_price_usd": quote_usd,
            "current_price_eur": quote_eur,
            "entry_levels": entry_list,
            "stop_loss": item.get("sl_usd"),
            "take_profit": item.get("tp_usd"),
            "status": status,
            "distance_pct": distance_pct,
            "notes": item.get("notes", "")
        })
        
    return results

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze watchlist and compare against live quotes.")
    parser.add_argument("--json-input", type=str, help="JSON string or path to JSON file containing watchlist entries")
    args = parser.parse_args()
    
    if args.json_input:
        try:
            with open(args.json_input, "r") as f:
                data = json.load(f)
        except Exception:
            data = json.loads(args.json_input)
        res = analyze_watchlist(data)
        print(json.dumps(res, indent=2))
