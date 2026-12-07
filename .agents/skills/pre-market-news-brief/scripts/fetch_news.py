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

def fetch_portfolio_news() -> List[Dict[str, Any]]:
    holdings = get_json(["sc", "broker", "holdings", "--json"]).get("data", {}).get("result", {}).get("items", [])
    news_items = []
    for h in holdings:
        isin = h.get("isin")
        if not isin:
            continue
        news_res = get_json(["sc", "broker", "security-news", "--isin", isin, "--json"])
        data = news_res.get("data", {}).get("result", {})
        news_items.append({
            "name": h.get("name"),
            "isin": isin,
            "news": data
        })
    return news_items

if __name__ == "__main__":
    items = fetch_portfolio_news()
    print(json.dumps({"count": len(items), "results": items}, indent=2))
