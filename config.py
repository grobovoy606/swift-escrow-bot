import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
CRYPTO_TOKEN = os.getenv("CRYPTO_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", 0))
COMMISSION_RATE = float(os.getenv("COMMISSION_RATE", 0.02))
NETWORK = os.getenv("NETWORK", "mainnet")
LOG_CHANNEL_ID = os.getenv("LOG_CHANNEL_ID")
GITHUB_URL = os.getenv("GITHUB_URL", "https://github.com/")

SUPPORTED_ASSETS =["USDT", "TON", "BTC", "ETH", "LTC", "BNB", "TRX", "USDC"]
