import os
from dotenv import load_dotenv

# Load .env file if it exists
load_dotenv()

# API URLs
DATA_API = os.getenv("DATA_API", "https://data-api.polymarket.com")
CLOB_API = os.getenv("CLOB_API", "https://clob.polymarket.com")
PROFILE_API = os.getenv("PROFILE_API", "https://gamma-api.polymarket.com")
