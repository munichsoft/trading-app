import sys
import json
import subprocess
from typing import List, Dict, Any

def get_json(cmd: List[str]) -> Dict[str, Any]:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except Exception:
        pass
    return {}

def fetch_stock_comparison_data(tickers: List[str]) -> List[Dict[str, Any]]:
    results = []
    for t in tickers:
        search = get_json(["sc", "broker", "search", t, "--json"])
        items = search.get("data", {}).get("result", {}).get("items", [])
        if items:
            top = items[0]
            isin = top.get("isin")
            quote_data = get_json(["sc", "broker", "quote", "--isin", isin, "--json"]).get("data", {}).get("result", {})
            results.append({
                "ticker": t.upper(),
                "name": top.get("name"),
                "isin": isin,
                "mid_price": quote_data.get("mid_price"),
                "currency": quote_data.get("currency")
            })
    return results

if __name__ == "__main__":
    tickers = sys.argv[1:] if len(sys.argv) > 1 else ["NVDA", "AVGO", "MRVL", "AMD"]
    data = fetch_stock_comparison_data(tickers)
    print(json.dumps(data, indent=2))
