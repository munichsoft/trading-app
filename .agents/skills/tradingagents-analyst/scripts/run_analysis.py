#!/usr/bin/env python3
import os
import sys
import json
import argparse
from datetime import datetime, timedelta
from pathlib import Path

# Add vendor/tradingagents to python path
REPO_ROOT = Path(__file__).resolve().parents[4]
VENDOR_TA = REPO_ROOT / "vendor" / "tradingagents"
VENV_PYTHON = VENDOR_TA / ".venv" / "bin" / "python"

if str(VENDOR_TA) not in sys.path:
    sys.path.insert(0, str(VENDOR_TA))

# Load .env if present
env_path = REPO_ROOT / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def detect_llm_provider():
    """Detect available LLM provider and configure best defaults."""
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        if os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
        return "google", "gemini-2.5-flash", "gemini-2.5-flash"
    elif os.environ.get("OPENAI_API_KEY"):
        return "openai", "gpt-4o-mini", "gpt-4o-mini"
    elif os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic", "claude-3-5-haiku-20241022", "claude-3-5-sonnet-20241022"
    elif os.environ.get("DEEPSEEK_API_KEY"):
        return "deepseek", "deepseek-chat", "deepseek-chat"
    return None, None, None


def fetch_quick_metrics(ticker: str):
    """Fetch quick fundamental and technical metrics via yfinance & stockstats."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    info = t.info or {}
    
    # Get history for technicals
    hist = t.history(period="6mo")
    sma_50 = float(hist["Close"].tail(50).mean()) if len(hist) >= 50 else None
    current_price = info.get("currentPrice") or (float(hist["Close"].iloc[-1]) if not hist.empty else 0.0)
    
    # Simple RSI 14
    rsi = None
    if len(hist) >= 15:
        delta = hist["Close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        rsi_series = 100 - (100 / (1 + rs))
        rsi = float(rsi_series.iloc[-1]) if not rsi_series.empty else None

    return {
        "ticker": ticker,
        "name": info.get("shortName", ticker),
        "price": current_price,
        "currency": info.get("currency", "USD"),
        "pe_forward": info.get("forwardPE"),
        "pe_trailing": info.get("trailingPE"),
        "peg": info.get("pegRatio"),
        "target_mean": info.get("targetMeanPrice"),
        "target_high": info.get("targetHighPrice"),
        "target_low": info.get("targetLowPrice"),
        "recommendation": info.get("recommendationKey", "N/A"),
        "sma_50": sma_50,
        "rsi_14": rsi,
    }


def run_full_tradingagents(ticker: str, max_rounds: int = 1):
    """Run TradingAgentsGraph full multi-agent consensus debate."""
    provider, quick_llm, deep_llm = detect_llm_provider()
    if not provider:
        raise ValueError("No LLM API key found in environment or .env file.")

    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    cfg = DEFAULT_CONFIG.copy()
    cfg["llm_provider"] = provider
    cfg["quick_think_llm"] = quick_llm
    cfg["deep_think_llm"] = deep_llm
    cfg["max_debate_rounds"] = max_rounds
    cfg["news_article_limit"] = 10
    cfg["global_news_article_limit"] = 5

    # Run graph
    ta = TradingAgentsGraph(debug=False, config=cfg)
    trade_date = datetime.now().strftime("%Y-%m-%d")
    state, decision = ta.propagate(ticker, trade_date)
    return decision


def main():
    parser = argparse.ArgumentParser(description="TradingAgents Multi-Agent Research & Consensus Tool")
    parser.add_argument("ticker", help="Stock ticker symbol (e.g. AVGO, GOOGL, VIST)")
    parser.add_argument("--rounds", type=int, default=1, help="Number of debate rounds (default: 1)")
    parser.add_argument("--metrics-only", action="store_true", help="Only fetch fundamental and technical metrics")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    ticker = args.ticker.upper().strip()
    provider, quick_llm, deep_llm = detect_llm_provider()

    if args.metrics_only or not provider:
        metrics = fetch_quick_metrics(ticker)
        if args.json:
            print(json.dumps(metrics, indent=2))
        else:
            print(f"=== Market & Technical Overview: {metrics['name']} ({ticker}) ===")
            print(f"Current Price: {metrics['currency']} {metrics['price']:.2f}")
            if metrics['pe_forward']:
                print(f"Forward P/E: {metrics['pe_forward']:.2f}x")
            if metrics['peg']:
                print(f"PEG Ratio: {metrics['peg']:.2f}")
            if metrics['rsi_14']:
                print(f"14-Day RSI: {metrics['rsi_14']:.2f}")
            if metrics['sma_50']:
                print(f"50-Day SMA: {metrics['currency']} {metrics['sma_50']:.2f}")
            if metrics['target_mean']:
                print(f"Wall St Target: {metrics['currency']} {metrics['target_mean']:.2f} (Rec: {metrics['recommendation'].upper()})")
            if not provider:
                print("\n[Notice] No LLM API Key detected (e.g. GEMINI_API_KEY, OPENAI_API_KEY).")
                print("To run the full 7-agent Bull vs. Bear debate, add your API key to .env:")
                print("echo 'GEMINI_API_KEY=your_key_here' >> .env")
        return

    try:
        print(f"[*] Running TradingAgents multi-agent debate for {ticker} using {provider} ({quick_llm})...")
        decision = run_full_tradingagents(ticker, max_rounds=args.rounds)
        if args.json:
            print(json.dumps(decision, indent=2, default=str))
        else:
            print("\n=== TradingAgents Multi-Agent Consensus Report ===")
            print(decision)
    except Exception as e:
        print(f"[!] TradingAgents execution encountered an issue: {e}", file=sys.stderr)
        print("[*] Falling back to quantitative market metrics:")
        metrics = fetch_quick_metrics(ticker)
        print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
