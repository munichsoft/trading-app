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

def calculate_moving_averages(isin: str, ticker_or_name: str = "") -> Dict[str, Any]:
    # Fetch 1y chart data
    chart_res = get_json(["sc", "broker", "chart", "--isin", isin, "--timeframe", "1y", "--json"])
    data_points = chart_res.get("data", {}).get("data_points", [])
    
    if not data_points:
        return {"ticker_name": ticker_or_name, "isin": isin, "error": "No chart data returned"}
        
    prices = [p.get("mid_price") for p in data_points if p.get("mid_price") is not None]
    if len(prices) == 0:
        return {"ticker_name": ticker_or_name, "isin": isin, "error": "Empty prices"}
        
    current_price = prices[-1]
    
    # Calculate SMA-50 and SMA-200 over available period
    sma_50 = sum(prices[-50:]) / len(prices[-50:]) if len(prices) >= 20 else current_price
    sma_200 = sum(prices) / len(prices) # Full 1y baseline
    
    diff_sma_200_pct = round(((current_price - sma_200) / sma_200) * 100, 2)
    diff_sma_50_pct = round(((current_price - sma_50) / sma_50) * 100, 2)
    
    if current_price > sma_50 and sma_50 > sma_200:
        trend = "🟢 Strong Bullish (Above 50 & 200 SMA)"
    elif current_price > sma_200:
        trend = "🟢 Bullish (Above 200 SMA)"
    elif current_price >= sma_200 * 0.97:
        trend = "🟡 Testing 200 SMA Support (±3%)"
    else:
        trend = "🔴 Bearish (Below 200 SMA)"
        
    return {
        "ticker_name": ticker_or_name,
        "isin": isin,
        "current_price": round(current_price, 2),
        "sma_50": round(sma_50, 2),
        "sma_200": round(sma_200, 2),
        "dist_to_sma_200_pct": diff_sma_200_pct,
        "dist_to_sma_50_pct": diff_sma_50_pct,
        "trend": trend,
        "52w_high": round(max(prices), 2),
        "52w_low": round(min(prices), 2)
    }

if __name__ == "__main__":
    test_isins = [
        {"name": "Nvidia (NVDA)", "isin": "US67066G1040"},
        {"name": "Alphabet (GOOG)", "isin": "US02079K3059"},
        {"name": "Broadcom (AVGO)", "isin": "US11135F1012"},
        {"name": "Meta Platforms (META)", "isin": "US30303M1027"},
        {"name": "Marvell (MRVL)", "isin": "US5738741041"},
        {"name": "MSCI World", "isin": "IE00B4L5Y983"}
    ]
    
    results = [calculate_moving_averages(item["isin"], item["name"]) for item in test_isins]
    print(json.dumps(results, indent=2))
