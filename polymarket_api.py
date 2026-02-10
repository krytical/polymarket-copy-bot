import requests
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import MarketOrderArgs, OrderType
from py_clob_client.order_builder.constants import BUY
from utils.constants import DATA_API, CLOB_API, PROFILE_API

def sanitize(text):
    """Deeply remove non-ASCII characters to prevent console encoding issues on Windows."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    
    try:
        clean_text = text.encode('ascii', errors='replace').decode('ascii')
        return clean_text.replace('\ufffd', '?').strip()
    except Exception:
        return "".join(c for c in text if ord(c) < 128).strip()

def get_profile_name(wallet_address: str) -> str:
    try:
        response = requests.get(f"{PROFILE_API}/public-profile", params={"address": wallet_address})
        response.raise_for_status()
        profile = response.json()
        name = profile.get("name") or profile.get("pseudonym") or wallet_address[:10] + "..."
        return sanitize(name)
    except Exception as e:
        return sanitize(f"Unknown ({str(e)})")

def get_positions(wallet_address: str) -> list:
    try:
        response = requests.get(
            f"{DATA_API}/positions",
            params={"user": wallet_address, "sizeThreshold": 0}
        )
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"DEBUG Error fetching positions: {sanitize(str(e))}")
        return []

def get_recent_active_trades(wallet_address: str, limit: int = 100) -> list:
    """Fetch recent trades for a user, returning a list of activity items."""
    try:
        response = requests.get(
            f"{DATA_API}/activity",
            params={"user": wallet_address, "limit": limit}
        )
        response.raise_for_status()
        activities = response.json()
        
        trades = []
        for activity in activities:
            if activity.get("type") == "TRADE":
                trades.append(activity)
        return trades
    except Exception as e:
        return []

def already_has_position(my_positions: list, conditionId: str, outcomeIndex: int) -> bool:
    key = lambda c, o: f"{c}_{o}"
    target_key = key(conditionId, outcomeIndex)
    my_keys = {key(p["conditionId"], p["outcomeIndex"]) for p in my_positions}
    return target_key in my_keys

def get_clob_client(private_key, chain_id, signature_type, funder):
    client = ClobClient(
        CLOB_API,
        key=private_key,
        chain_id=chain_id,
        signature_type=signature_type,
        funder=funder
    )
    creds = client.derive_api_key()
    client.set_api_creds(creds)
    return client

def place_bet(client, token_id: str, amount: float):
    order = MarketOrderArgs(
        token_id=token_id,
        amount=amount,
        side=BUY,
        order_type=OrderType.FOK
    )
    signed_order = client.create_market_order(order)
    client.post_order(signed_order, OrderType.FOK)
