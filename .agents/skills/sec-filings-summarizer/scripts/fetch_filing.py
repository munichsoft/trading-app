import sys
import json
import urllib.request
from typing import Dict, Any

def get_sec_ticker_cik(ticker: str) -> str:
    """Helper to resolve CIK from ticker for SEC EDGAR queries."""
    headers = {"User-Agent": "AntigravityAnalyst mehul@example.com"}
    url = "https://www.sec.gov/files/company_tickers.json"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            for item in data.values():
                if item.get("ticker", "").upper() == ticker.upper():
                    cik = str(item.get("cik_str")).zfill(10)
                    return cik
    except Exception:
        pass
    return ""

if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    cik = get_sec_ticker_cik(ticker)
    print(json.dumps({
        "ticker": ticker.upper(),
        "cik": cik,
        "sec_edgar_url": f"https://data.sec.gov/submissions/CIK{cik}.json" if cik else None
    }, indent=2))
