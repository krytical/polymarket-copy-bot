import requests
from py_clob_client.clob_types import BalanceAllowanceParams, AssetType
from .constants import DATA_API

def get_my_balance(client) -> float:
    try:
        params = BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
        result = client.get_balance_allowance(params)

        balance_str = result.get("balance", "0")
        return float(balance_str)
    except Exception as e:
        raise Exception(f"Failed to fetch balance via Polymarket API: {str(e)}")

def get_target_positions_value(wallet_address: str, client=None) -> float:
    try:
        response = requests.get(
            f"{DATA_API}/value",
            params={"user": wallet_address}
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list) and len(data) > 0:
            return float(data[0].get("value", 0.0))
        return 0.0
    except Exception as e:
        print(f"DEBUG Error fetching target positions value: {str(e)}")
        return 0.0