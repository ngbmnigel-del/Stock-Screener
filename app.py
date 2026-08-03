import streamlit as st
import os
import requests
import pandas as pd
import json
import re
import time
from pathlib import Path
from datetime import datetime, timedelta
from dotenv import load_dotenv

# --- QUOTA TRACKING ---
QUOTA_FILE = Path("quota.json")
DAILY_QUOTA = 250

def get_quota_used_today():
    today = datetime.now().strftime("%Y-%m-%d")
    if not QUOTA_FILE.exists():
        return 0
    with open(QUOTA_FILE, "r") as f:
        data = json.load(f)
    if data.get("date") != today:
        return 0
    return data.get("calls_used", 0)

def increment_quota(n_calls=1):
    today = datetime.now().strftime("%Y-%m-%d")
    current = get_quota_used_today()
    with open(QUOTA_FILE, "w") as f:
        json.dump({"date": today, "calls_used": current + n_calls}, f)

CALLS_PER_TICKER = {
    "income_statement": 2,   # annual + quarterly
    "business_model": 0,     # not built yet
    "balance_sheet": 0,
    "cash_flow": 0,
    "ratio_analysis": 0,
    "valuation": 0,
    "macro_sector": 0,
}

def estimate_calls_needed(tickers, active_subtopics):
    cost_per_ticker = sum(CALLS_PER_TICKER[s] for s in active_subtopics)
    return cost_per_ticker * len(tickers)

def check_and_gate(tickers, active_subtopics):
    needed = estimate_calls_needed(tickers, active_subtopics)
    remaining = DAILY_QUOTA - get_quota_used_today()
    if needed > remaining:
        st.error(
            f"This run needs ~{needed} API calls, only {remaining} left today "
            f"(FMP free tier resets daily). Reduce tickers or wait until quota resets."
        )
        st.stop()

load_dotenv()
api_key = os.getenv("FMP_API_KEY") or st.secrets.get("FMP_API_KEY")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'JetBrains Mono', monospace;
}

h1, h2, h3 {
    font-family: 'JetBrains Mono', monospace !important;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.02em;
    border-bottom: 2px solid #C9A15C;
    padding-bottom: 0.4rem;
}

.stButton > button {
    font-family: 'JetBrains Mono', monospace;
    font-weight: 700;
    background-color: transparent;
    color: #C9A15C;
    border: 1px solid #C9A15C;
    border-radius: 0;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    font-size: 0.85rem;
    padding: 0.5rem 1.5rem;
}

.stButton > button:hover {
    background-color: #C9A15C;
    color: #0F1720;
}

[data-testid="stTextInput"] input {
    font-family: 'JetBrains Mono', monospace;
    border: 1px solid #2A3542;
    border-radius: 0;
}

[data-testid="stDataFrame"] {
    font-family: 'JetBrains Mono', monospace;
}
}

[data-testid="stDataFrame"] {
    font-family: 'IBM Plex Mono', monospace;
}

[data-testid="stDataFrame"] div[class*="dataframe"] {
    overflow-x: auto !important;
}

[data-testid="stDataFrame"] ::-webkit-scrollbar {
    height: 12px !important;
}

[data-testid="stDataFrame"] ::-webkit-scrollbar-track {
    background: #1B2530;
}

[data-testid="stDataFrame"] ::-webkit-scrollbar-thumb {
    background-color: #C9A15C;
    border-radius: 6px;
    border: 2px solid #1B2530;
}
</style>
""", unsafe_allow_html=True)

CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)
CACHE_MAX_AGE_HOURS = 24


def get_cached_or_fetch(cache_key, url):
    cache_file = CACHE_DIR / f"{cache_key}.json"
    if cache_file.exists():
        age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
        if age < timedelta(hours=CACHE_MAX_AGE_HOURS):
            with open(cache_file, "r") as f:
                return json.load(f)
    time.sleep(0.3)  # small pause to avoid tripping FMP's burst rate limit
    response = requests.get(url)
    data = response.json()
    if isinstance(data, dict) and ("Error Message" in data or "error" in data):
        raise ValueError(f"FMP API error: {data}")
    with open(cache_file, "w") as f:
        json.dump(data, f)
    increment_quota(1)  # only counts real network calls, not cache hits
    return data

def get_annual_data(symbol):
    url = f"https://financialmodelingprep.com/stable/income-statement?symbol={symbol}&period=annual&limit=5&apikey={api_key}"
    return get_cached_or_fetch(f"{symbol}_income_annual", url)


def get_quarterly_data(symbol):
    url = f"https://financialmodelingprep.com/stable/income-statement?symbol={symbol}&period=quarter&limit=5&apikey={api_key}"
    return get_cached_or_fetch(f"{symbol}_income_quarterly", url)


def parse_percent(val):
    if val is None or val == "N/A" or val == "":
        return None
    first_part = str(val).split(",")[0].strip()
    match = re.search(r"-?\d+\.?\d*", first_part)
    return float(match.group()) if match else None


def hex_gradient(ratio):
    rust = (0xC1, 0x55, 0x3C)
    green = (0x3F, 0xA7, 0x72)
    r = int(rust[0] + (green[0] - rust[0]) * ratio)
    g = int(rust[1] + (green[1] - rust[1]) * ratio)
    b = int(rust[2] + (green[2] - rust[2]) * ratio)
    return f"#{r:02X}{g:02X}{b:02X}"


INVERTED_COLS = {"SG&A % of Revenue Trend", "Share Count Change (YoY)"}
UNCOLORED_COLS = {"Ticker", "Peer Avg Net Margin"}


def build_style_df(display_df):
    style_df = pd.DataFrame("", index=display_df.index, columns=display_df.columns)
    for col in display_df.columns:
        if col in UNCOLORED_COLS:
            continue
        values = display_df[col].apply(parse_percent)
        valid = values.dropna()
        if len(valid) < 2:
            continue
        vmin, vmax = valid.min(), valid.max()
        if vmin == vmax:
            continue
        for idx in display_df.index:
            v = values[idx]
            if pd.isna(v):
                continue
            ratio = (v - vmin) / (vmax - vmin)
            if col in INVERTED_COLS:
                ratio = 1 - ratio
            style_df.at[idx, col] = f"color: {hex_gradient(ratio)}; font-weight: 700"
    return style_df


def get_income_statement_metrics(symbol, peer_map):
    result = {}
    trends = {}
    try:
        annual = get_annual_data(symbol)
        quarterly = get_quarterly_data(symbol)
        years = [item["date"][:4] for item in annual]

        revenues = [item["revenue"] for item in annual]
        gross_profits = [item["grossProfit"] for item in annual]
        operating_incomes = [item["operatingIncome"] for item in annual]
        ebitdas = [item["ebitda"] for item in annual]
        sga = [item["sellingGeneralAndAdministrativeExpenses"] for item in annual]
        rnd = [item["researchAndDevelopmentExpenses"] for item in annual]
        net_incomes = [item["netIncome"] for item in annual]
        eps_diluted = [item["epsDiluted"] for item in annual]
        shares_diluted = [item["weightedAverageShsOutDil"] for item in annual]

        rev_q = [item["revenue"] for item in quarterly]
        eps_q = [item["epsDiluted"] for item in quarterly]

        if len(revenues) >= 5:
            result["4Y Revenue CAGR"] = f"{((revenues[0] / revenues[4]) ** (1/4) - 1) * 100:.2f}%"
        if len(revenues) >= 3:
            result["2Y Stacked Revenue Growth"] = f"{(revenues[0] / revenues[2] - 1) * 100:.2f}%"
        if len(rev_q) >= 5:
            result["MRQ YoY Revenue Growth"] = f"{(rev_q[0] / rev_q[4] - 1) * 100:.2f}%"

        def to_chrono(values):
            return list(reversed(values))

        trends["Gross Margin"] = {"years": to_chrono(years), "values": to_chrono([g / r * 100 for g, r in zip(gross_profits, revenues)])}
        trends["Operating Margin"] = {"years": to_chrono(years), "values": to_chrono([o / r * 100 for o, r in zip(operating_incomes, revenues)])}
        trends["EBITDA Margin"] = {"years": to_chrono(years), "values": to_chrono([e / r * 100 for e, r in zip(ebitdas, revenues)])}
        trends["SG&A % of Revenue"] = {"years": to_chrono(years), "values": to_chrono([s / r * 100 for s, r in zip(sga, revenues)])}
        trends["R&D % of Revenue"] = {"years": to_chrono(years), "values": to_chrono([rd / r * 100 for rd, r in zip(rnd, revenues)])}
        trends["Net Income Margin"] = {"years": to_chrono(years), "values": to_chrono([n / r * 100 for n, r in zip(net_incomes, revenues)])}

        peer_margins = []
        for peer in peer_map.get(symbol, []):
            try:
                peer_annual = get_annual_data(peer)
                peer_margins.append(peer_annual[0]["netIncome"] / peer_annual[0]["revenue"])
            except Exception:
                continue
        if peer_margins:
            result["Peer Avg Net Margin"] = f"{(sum(peer_margins) / len(peer_margins)) * 100:.2f}%"

        if len(eps_diluted) >= 5:
            result["4Y EPS CAGR"] = f"{((eps_diluted[0] / eps_diluted[4]) ** (1/4) - 1) * 100:.2f}%"
        if len(eps_diluted) >= 3:
            result["2Y Stacked EPS Growth"] = f"{(eps_diluted[0] / eps_diluted[2] - 1) * 100:.2f}%"
        if len(eps_q) >= 5:
            result["MRQ YoY EPS Growth"] = f"{(eps_q[0] / eps_q[4] - 1) * 100:.2f}%"

        if len(net_incomes) >= 2 and len(shares_diluted) >= 2:
            ni_growth = net_incomes[0] / net_incomes[1] - 1
            share_change = shares_diluted[0] / shares_diluted[1] - 1
            result["Net Income Growth (YoY)"] = f"{ni_growth * 100:.2f}%"
            result["Share Count Change (YoY)"] = f"{share_change * 100:.2f}%"

    except Exception as e:
        result["Error"] = str(e)

    return result, trends


with st.sidebar:
    st.header("Screener Controls")
    tickers_input = st.text_input(
    "Enter tickers separated by commas",
    value="",
    placeholder="AAPL,MSFT,GOOGL,JPM,XOM")
    tickers = [t.strip().upper() for t in tickers_input.split(",") if t.strip()]

    peer_map = {}
    with st.expander("Set peer tickers (optional, used for Peer Avg Net Margin)"):
        for ticker in tickers:
            peers_input = st.text_input(f"Peers for {ticker}", key=f"peers_{ticker}")
            peer_map[ticker] = [p.strip().upper() for p in peers_input.split(",") if p.strip()]

    run_clicked = st.button("Run Screener")

if run_clicked:
    if not tickers:
        st.warning("Enter at least one ticker.")
        st.stop()

    active_subtopics = ["income_statement"]
    check_and_gate(tickers, active_subtopics)

    with st.spinner("Pulling data..."):
        rows = []
        all_trends = {}
        for symbol in tickers:
            metrics, trends = get_income_statement_metrics(symbol, peer_map)
            rows.append(metrics)
            all_trends[symbol] = trends
        df = pd.DataFrame(rows, index=tickers)
        df.index.name = "Ticker"

    st.subheader("Income Statement")
    with st.container(border=True):
        with st.expander("Metrics", expanded=True):
            style_df = build_style_df(df)
            styled = df.style.apply(lambda col: style_df[col.name], axis=0)
            st.dataframe(styled, use_container_width=True, height=250)

        with st.expander("5-Year Trend", expanded=True):
            metric_names = list(all_trends[tickers[0]].keys())
            tabs = st.tabs(metric_names)
            for tab, metric_name in zip(tabs, metric_names):
                with tab:
                    combined = pd.DataFrame()
                    for symbol in tickers:
                        trend = all_trends[symbol].get(metric_name)
                        if trend:
                            series = pd.Series(trend["values"], index=trend["years"], name=symbol)
                            combined = pd.concat([combined, series], axis=1)
                    st.caption(f"{metric_name} (%)")
                    st.line_chart(combined)