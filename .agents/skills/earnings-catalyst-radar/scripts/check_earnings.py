import sys
import json
import subprocess
from datetime import datetime
from typing import Dict, Any, List

def get_json(cmd: List[str]) -> Dict[str, Any]:
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except Exception:
        pass
    return {}

def get_portfolio_isins() -> List[Dict[str, str]]:
    holdings = get_json(["sc", "broker", "holdings", "--json"]).get("data", {}).get("result", {}).get("items", [])
    return [{"name": h.get("name"), "isin": h.get("isin"), "type": h.get("security_type")} for h in holdings]

if __name__ == "__main__":
    isins = get_portfolio_isins()
    print(json.dumps({
        "timestamp": datetime.now().isoformat(),
        "holdings_count": len(isins),
        "holdings": isins
    }, indent=2))
