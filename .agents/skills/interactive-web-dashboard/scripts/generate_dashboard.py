import os
import json
import subprocess
from datetime import datetime

os.environ["PATH"] = f"/Users/mehul/.local/bin:/opt/homebrew/bin:/usr/local/bin:{os.environ.get('PATH', '')}"

def get_json(cmd):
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

def build_html_dashboard(output_file: str = "portfolio_dashboard.html"):
    overview = get_json(["sc", "broker", "overview", "--json"]).get("data", {}).get("result", {})
    cash = get_json(["sc", "broker", "cash-breakdown", "--json"]).get("data", {}).get("result", {})
    overnight = get_json(["sc", "overnight", "--json"]).get("data", {}).get("result", {})
    holdings = get_json(["sc", "broker", "holdings", "--json"]).get("data", {}).get("result", {}).get("items", [])
    alerts_data = get_json(["sc", "broker", "price-alerts", "--json"]).get("data", {}).get("result", {}).get("items", [])
    
    val = overview.get("valuation", {})
    total_val = val.get("total", 0.0)
    sec_val = val.get("securities", 0.0)
    crypto_val = val.get("crypto", 0.0)
    cash_val = cash.get("cash_balance", 0.0)
    overnight_val = overnight.get("balance", 0.0)
    
    sec_pct = (sec_val / total_val * 100) if total_val > 0 else 0
    crypto_pct = (crypto_val / total_val * 100) if total_val > 0 else 0
    cash_pct = (cash_val / total_val * 100) if total_val > 0 else 0

    # Total Unrealized P&L
    total_cost = 0.0
    total_unrealized_gain = 0.0
    
    holdings_rows = ""
    for h in holdings:
        name = h.get("name", "Unknown")
        qty = h.get("quantity", 0)
        fifo = h.get("fifo_price", 0)
        quote = h.get("quote_mid_price", 0)
        v = h.get("valuation", 0)
        cost = fifo * qty
        gain = v - cost
        total_cost += cost
        total_unrealized_gain += gain
        pct = ((quote - fifo) / fifo * 100) if fifo > 0 else 0
        gain_class = "positive" if gain >= 0 else "negative"
        sign = "+" if gain >= 0 else ""
        p5_target = fifo * 1.05
        p5_badge = '<span class="badge badge-success">Target Hit</span>' if pct >= 5.0 else f'<span class="badge badge-pending">€{p5_target:.2f}</span>'
        
        holdings_rows += f"""
        <tr>
            <td><strong>{name}</strong><br><span class="text-muted" style="font-size:12px;">{h.get('isin')}</span></td>
            <td>{qty:,.2f}</td>
            <td>€{fifo:,.2f}</td>
            <td>€{quote:,.2f}</td>
            <td>€{v:,.2f}</td>
            <td class="{gain_class}"><strong>{sign}€{gain:,.2f}</strong> ({sign}{pct:.2f}%)</td>
            <td>{p5_badge}</td>
        </tr>
        """

    total_unrealized_pct = (total_unrealized_gain / total_cost * 100) if total_cost > 0 else 0
    total_pnl_sign = "+" if total_unrealized_gain >= 0 else ""
    total_pnl_class = "positive" if total_unrealized_gain >= 0 else "negative"

    # Process Price Alerts
    active_alerts = [a for a in alerts_data if a.get("is_active")]
    alerts_rows = ""
    for a in active_alerts:
        name = a.get("name", "Unknown")
        isin = a.get("isin", "")
        price = a.get("price", 0.0)
        direction = a.get("direction", "")
        dir_class = "dir-down" if direction == "DOWN" else "dir-up"
        dir_icon = "▼ DOWN" if direction == "DOWN" else "▲ UP"
        
        alerts_rows += f"""
        <tr>
            <td><strong>{name}</strong><br><span class="text-muted" style="font-size:12px;">{isin}</span></td>
            <td><strong style="color: #fff; font-size: 15px;">€{price:,.2f}</strong></td>
            <td><span class="dir-badge {dir_class}">{dir_icon}</span></td>
            <td><span class="badge badge-success">Active</span></td>
        </tr>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Scalable Capital Portfolio & Radar Dashboard</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {{
            --bg: #0b0f19;
            --card-bg: rgba(23, 32, 54, 0.7);
            --border: rgba(255, 255, 255, 0.08);
            --primary: #38bdf8;
            --accent: #28ebcf;
            --green: #10b981;
            --red: #ef4444;
            --amber: #f59e0b;
            --text: #f3f4f6;
            --text-muted: #9ca3af;
        }}
        * {{ box-sizing: border-box; }}
        body {{
            font-family: 'Outfit', -apple-system, BlinkMacSystemFont, sans-serif;
            background: radial-gradient(circle at 80% 10%, #1e1b4b 0%, #0b0f19 65%);
            color: var(--text);
            margin: 0;
            padding: 30px 20px;
            min-height: 100vh;
        }}
        .container {{
            max-width: 1280px;
            margin: 0 auto;
        }}
        header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 25px;
            border-bottom: 1px solid var(--border);
            padding-bottom: 20px;
        }}
        h1 {{
            font-size: 30px;
            font-weight: 700;
            margin: 0;
            background: linear-gradient(90deg, #38bdf8, #28ebcf);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        .time {{ color: var(--text-muted); font-size: 14px; margin-top: 4px; }}
        .header-badges {{ display: flex; gap: 10px; align-items: center; }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
            gap: 18px;
            margin-bottom: 25px;
        }}
        .card {{
            background: var(--card-bg);
            backdrop-filter: blur(14px);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 22px;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
            transition: transform 0.2s ease, border-color 0.2s ease;
        }}
        .card:hover {{
            transform: translateY(-2px);
            border-color: rgba(56, 189, 248, 0.3);
        }}
        .card-title {{ font-size: 12px; font-weight: 600; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.6px; }}
        .card-value {{ font-size: 28px; font-weight: 700; margin-top: 8px; color: #fff; }}
        .card-sub {{ font-size: 13px; color: var(--accent); margin-top: 5px; }}

        /* Allocation Bar */
        .allocation-container {{
            margin-bottom: 25px;
            background: var(--card-bg);
            backdrop-filter: blur(14px);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 20px 24px;
        }}
        .alloc-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
        }}
        .alloc-title {{ font-size: 14px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-muted); }}
        .alloc-legend {{ display: flex; gap: 18px; font-size: 13px; }}
        .legend-item {{ display: flex; align-items: center; gap: 6px; }}
        .legend-dot {{ width: 10px; height: 10px; border-radius: 50%; }}
        .alloc-bar {{
            height: 12px;
            border-radius: 6px;
            background: rgba(255, 255, 255, 0.05);
            overflow: hidden;
            display: flex;
        }}
        .alloc-seg-sec {{ background: linear-gradient(90deg, #38bdf8, #0ea5e9); width: {sec_pct:.1f}%; }}
        .alloc-seg-crypto {{ background: linear-gradient(90deg, #f59e0b, #d97706); width: {crypto_pct:.1f}%; }}
        .alloc-seg-cash {{ background: linear-gradient(90deg, #10b981, #059669); width: {cash_pct:.1f}%; }}

        /* Two column layout for tables */
        .dashboard-sections {{
            display: grid;
            grid-template-columns: 2fr 1fr;
            gap: 22px;
        }}
        @media (max-width: 1024px) {{
            .dashboard-sections {{ grid-template-columns: 1fr; }}
        }}

        .table-card {{
            background: var(--card-bg);
            backdrop-filter: blur(14px);
            border: 1px solid var(--border);
            border-radius: 16px;
            overflow: hidden;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
        }}
        .table-card-header {{
            padding: 18px 22px;
            border-bottom: 1px solid var(--border);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .table-card-header h2 {{ margin: 0; font-size: 17px; font-weight: 600; }}
        table {{
            width: 100%;
            border-collapse: collapse;
            text-align: left;
        }}
        th {{
            font-size: 12px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            color: var(--text-muted);
            padding: 13px 18px;
            border-bottom: 1px solid var(--border);
            background: rgba(0, 0, 0, 0.15);
        }}
        td {{
            padding: 14px 18px;
            border-bottom: 1px solid var(--border);
            font-size: 14px;
        }}
        tr:hover td {{ background: rgba(255, 255, 255, 0.02); }}
        .positive {{ color: var(--green); }}
        .negative {{ color: var(--red); }}
        .text-muted {{ color: var(--text-muted); }}

        .badge {{
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 11px;
            font-weight: 600;
            display: inline-block;
        }}
        .badge-success {{ background: rgba(16, 185, 129, 0.15); color: var(--green); border: 1px solid rgba(16, 185, 129, 0.4); }}
        .badge-pending {{ background: rgba(56, 189, 248, 0.1); color: var(--primary); border: 1px solid rgba(56, 189, 248, 0.3); }}
        .badge-info {{ background: rgba(99, 102, 241, 0.15); color: #818cf8; border: 1px solid rgba(99, 102, 241, 0.4); }}

        .dir-badge {{
            padding: 3px 8px;
            border-radius: 6px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.5px;
        }}
        .dir-down {{ background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3); }}
        .dir-up {{ background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div>
                <h1>Scalable Capital Portfolio Intelligence</h1>
                <div class="time">Live Broker Sync • {datetime.now().strftime('%d %b %Y, %H:%M:%S')}</div>
            </div>
            <div class="header-badges">
                <span class="badge badge-info">Account: Mehul Chopada</span>
                <span class="badge badge-success">● Read-Only Connected</span>
            </div>
        </header>

        <div class="grid">
            <div class="card">
                <div class="card-title">Total Portfolio Value</div>
                <div class="card-value">€{total_val:,.2f}</div>
                <div class="card-sub">Securities + Crypto + Cash</div>
            </div>
            <div class="card">
                <div class="card-title">Unrealized Holdings P&L</div>
                <div class="card-value {total_pnl_class}">{total_pnl_sign}€{total_unrealized_gain:,.2f}</div>
                <div class="card-sub {total_pnl_class}">{total_pnl_sign}{total_unrealized_pct:.2f}% Total Return</div>
            </div>
            <div class="card">
                <div class="card-title">Securities (Stocks & ETFs)</div>
                <div class="card-value">€{sec_val:,.2f}</div>
                <div class="card-sub">{sec_pct:.1f}% of allocation</div>
            </div>
            <div class="card">
                <div class="card-title">Available Cash & Overnight</div>
                <div class="card-value">€{cash_val:,.2f}</div>
                <div class="card-sub">Overnight: €{overnight_val:,.2f} (2.50% p.a.)</div>
            </div>
        </div>

        <div class="allocation-container">
            <div class="alloc-header">
                <div class="alloc-title">Asset Allocation Distribution</div>
                <div class="alloc-legend">
                    <div class="legend-item"><div class="legend-dot" style="background:#0ea5e9;"></div> Securities ({sec_pct:.1f}%)</div>
                    <div class="legend-item"><div class="legend-dot" style="background:#f59e0b;"></div> Crypto ({crypto_pct:.1f}%)</div>
                    <div class="legend-item"><div class="legend-dot" style="background:#10b981;"></div> Cash ({cash_pct:.1f}%)</div>
                </div>
            </div>
            <div class="alloc-bar">
                <div class="alloc-seg-sec"></div>
                <div class="alloc-seg-crypto"></div>
                <div class="alloc-seg-cash"></div>
            </div>
        </div>

        <div class="dashboard-sections">
            <!-- Active Holdings -->
            <div class="table-card">
                <div class="table-card-header">
                    <h2>Active Holdings & +5% Take-Profit Targets</h2>
                    <span class="badge badge-pending">{len(holdings)} Positions</span>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>Asset</th>
                            <th>Qty</th>
                            <th>FIFO Buy</th>
                            <th>Current</th>
                            <th>Valuation</th>
                            <th>Unrealized P&L</th>
                            <th>+5% Target</th>
                        </tr>
                    </thead>
                    <tbody>
                        {holdings_rows}
                    </tbody>
                </table>
            </div>

            <!-- Price Alerts Radar -->
            <div class="table-card">
                <div class="table-card-header">
                    <h2>Active Price Alerts Radar</h2>
                    <span class="badge badge-success">{len(active_alerts)} Active</span>
                </div>
                <div style="max-height: 520px; overflow-y: auto;">
                    <table>
                        <thead>
                            <tr>
                                <th>Security</th>
                                <th>Alert Price</th>
                                <th>Direction</th>
                                <th>Status</th>
                            </tr>
                        </thead>
                        <tbody>
                            {alerts_rows}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
"""
    with open(output_file, "w") as f:
        f.write(html)
    return output_file

if __name__ == "__main__":
    path = build_html_dashboard()
    print(f"Dashboard generated successfully at: {path}")
