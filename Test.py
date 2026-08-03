from dotenv import load_dotenv
import os
import requests
import pandas as pd
import json
from pathlib import Path
from datetime import datetime, timedelta

load_dotenv()
api_key = os.getenv("FMP_API_KEY")


# Manually defined peer groups for sector-average net margin comparison.
# Not a true GICS sector average - just an average of these hand-picked peers.
tickers_input = input("Enter 5 tickers separated by commas (e.g. AAPL,MSFT,GOOGL,JPM,XOM): ")
tickers = [t.strip().upper() for t in tickers_input.split(",")]

PEER_MAP = {}
for ticker in tickers:
    peers_input = input(f"Enter 2 peer tickers for {ticker} (comma separated, or press Enter to skip): ")
    if peers_input.strip():
        PEER_MAP[ticker] = [p.strip().upper() for p in peers_input.split(",")]
    else:
        PEER_MAP[ticker] = []


CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)
CACHE_MAX_AGE_HOURS = 24


def get_cached_or_fetch(cache_key, url):
    """Checks for a local cached response before hitting the API."""
    cache_file = CACHE_DIR / f"{cache_key}.json"

    if cache_file.exists():
        age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
        if age < timedelta(hours=CACHE_MAX_AGE_HOURS):
            with open(cache_file, "r") as f:
                return json.load(f)

    response = requests.get(url)
    data = response.json()

    with open(cache_file, "w") as f:
        json.dump(data, f)

    return data


def get_annual_data(symbol):
    url = f"https://financialmodelingprep.com/stable/income-statement?symbol={symbol}&period=annual&limit=5&apikey={api_key}"
    return get_cached_or_fetch(f"{symbol}_income_annual", url)


def get_quarterly_data(symbol):
    url = f"https://financialmodelingprep.com/stable/income-statement?symbol={symbol}&period=quarter&limit=5&apikey={api_key}"
    return get_cached_or_fetch(f"{symbol}_income_quarterly", url)


def format_trend(values):
    """Formats a list of decimal ratios as a comma-separated % string, newest first."""
    return ", ".join(f"{v * 100:.2f}%" for v in values if v is not None)


def get_income_statement_metrics(symbol):
    result = {}

    try:
        annual = get_annual_data(symbol)
        quarterly = get_quarterly_data(symbol)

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

        # --- Revenue growth ---
        if len(revenues) >= 5:
            result["4Y Revenue CAGR"] = f"{((revenues[0] / revenues[4]) ** (1/4) - 1) * 100:.2f}%"
        if len(revenues) >= 3:
            result["2Y Stacked Revenue Growth"] = f"{(revenues[0] / revenues[2] - 1) * 100:.2f}%"
        if len(rev_q) >= 5:
            result["MRQ YoY Revenue Growth"] = f"{(rev_q[0] / rev_q[4] - 1) * 100:.2f}%"

        # --- Margin trends (5yr, newest first) ---
        result["Gross Margin Trend"] = format_trend([g / r for g, r in zip(gross_profits, revenues)])
        result["Operating Margin Trend"] = format_trend([o / r for o, r in zip(operating_incomes, revenues)])
        result["EBITDA Margin Trend"] = format_trend([e / r for e, r in zip(ebitdas, revenues)])
        result["SG&A % of Revenue Trend"] = format_trend([s / r for s, r in zip(sga, revenues)])
        result["R&D % of Revenue Trend"] = format_trend([rd / r for rd, r in zip(rnd, revenues)])
        result["Net Income Margin Trend"] = format_trend([n / r for n, r in zip(net_incomes, revenues)])

        # --- Peer-average net margin (most recent year) ---
        peer_margins = []
        for peer in PEER_MAP.get(symbol, []):
            try:
                peer_annual = get_annual_data(peer)
                peer_margins.append(peer_annual[0]["netIncome"] / peer_annual[0]["revenue"])
            except Exception:
                continue
        if peer_margins:
            result["Peer Avg Net Margin"] = f"{(sum(peer_margins) / len(peer_margins)) * 100:.2f}%"

        # --- Diluted EPS growth ---
        if len(eps_diluted) >= 5:
            result["4Y EPS CAGR"] = f"{((eps_diluted[0] / eps_diluted[4]) ** (1/4) - 1) * 100:.2f}%"
        if len(eps_diluted) >= 3:
            result["2Y Stacked EPS Growth"] = f"{(eps_diluted[0] / eps_diluted[2] - 1) * 100:.2f}%"
        if len(eps_q) >= 5:
            result["MRQ YoY EPS Growth"] = f"{(eps_q[0] / eps_q[4] - 1) * 100:.2f}%"

        # --- EPS growth decomposition: net income growth vs share count change ---
        if len(net_incomes) >= 2 and len(shares_diluted) >= 2:
            ni_growth = net_incomes[0] / net_incomes[1] - 1
            share_change = shares_diluted[0] / shares_diluted[1] - 1
            result["Net Income Growth (YoY)"] = f"{ni_growth * 100:.2f}%"
            result["Share Count Change (YoY)"] = f"{share_change * 100:.2f}%"

    except Exception as e:
        result["Error"] = str(e)

    return result


rows = []

for symbol in tickers:
    row = {"Ticker": symbol}
    row.update(get_income_statement_metrics(symbol))
    rows.append(row)

df = pd.DataFrame(rows)
pd.set_option("display.max_columns", None)
pd.set_option("display.width", None)
print(df)