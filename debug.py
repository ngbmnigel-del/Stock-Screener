import requests
from dotenv import load_dotenv
import os

load_dotenv()
api_key = os.getenv("FMP_API_KEY")

url = f"https://financialmodelingprep.com/stable/income-statement?symbol=GOOGL&period=quarter&limit=5&apikey={api_key}"
response = requests.get(url)
for item in response.json():
    print(item["date"], item["epsDiluted"])