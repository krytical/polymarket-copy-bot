import streamlit as st
import requests
import subprocess
import os
import signal
import time
import sys
from datetime import datetime

# Import shared API logic
from polymarket_api import get_profile_name, get_positions, get_recent_active_trades, get_clob_client
from utils.get_balance import get_my_balance, get_target_positions_value

st.set_page_config(page_title="Polymarket Copy Bot", page_icon="Robot", layout="wide")

@st.fragment(run_every="60s")
def target_value_metric(address):
    if address:
        try:
            val = get_target_positions_value(address)
            timestamp = datetime.now().strftime('%H:%M')
            st.metric(
                f"Target Position Value (Refreshed {timestamp})",
                f"${val:,.2f}"
            )
        except Exception as e:
            st.error(f"Could not fetch target's position value: {e}")
    else:
        st.info("Enter target address to see their position value.")

@st.fragment(run_every="60s")
def my_balance_metric(private_key, signature_type, funder_address):
    if private_key:
        try:
            # Try to get balance via API
            temp_client = get_clob_client(private_key, 137, signature_type, funder_address)
            current_bal = get_my_balance(temp_client)
            timestamp = datetime.now().strftime('%H:%M')

            st.metric(
                f"Your Balance (Refreshed {timestamp})",
                f"${current_bal:,.2f}"
            )
        except Exception as e:
            st.error(f"Could not fetch your balance: {e}")
    else:
        st.info("Enter private key to see your balance.")

st.title("Polymarket Copy Bot")

st.markdown("""
This tool runs a background bot to copy trades.
It aggregates trades to detect hedging and only copies net directional bets.
""")

# --- Sidebar Configuration ---
with st.sidebar:
    st.header("Configuration")
    
    target_address = st.text_input(
        "Target Wallet Address", 
        value="0x63ce342161250d705dc0b16df89036c8e5f9ba9a", # Defaulting to known trader for ease
        help="The wallet address of the user you want to copy."
    )
    
    funder_address = st.text_input(
        "Your Wallet Address",
        value=st.secrets.get("FUNDER_ADDRESS", ""),
        help="Your generic wallet address (e.g., MetaMask address)."
    )

    private_key = st.text_input(
        "Your Private Key",
        value=st.secrets.get("PRIVATE_KEY", ""),
        type="password",
        help="The private key for your wallet. Passed securely to the bot process."
    )

    signature_type = st.selectbox(
        "Signature Type",
        options=[0, 1, 2],
        index=1,
        format_func=lambda x: {0: "0 - EOA (Wallets)", 1: "1 - Email/Magic", 2: "2 - Browser Proxy"}.get(x, str(x))
    )

    my_balance_metric(private_key, signature_type, funder_address)
    target_value_metric(target_address)

    st.markdown("---")
    st.markdown("### Bot Settings")
    copy_strategy = st.selectbox(
        "Copy Strategy",
        options=[0, 1, 2],
        index=0,
        format_func=lambda x: {0: "Percentage", 1: "Fixed Amount", 2: "Adapt"}.get(x, str(x))
    )
    
    bet_amount = st.number_input(
        "Bet Amount ($)",
        min_value=0.01,
        value=2.0,
        step=0.5,
        format="%.2f"
    )
    
    dry_run = st.checkbox(
        "Dry Run (Preview Only)",
        value=True,
        help="If checked, no actual bets will be placed."
    )
    window_choice = st.slider("Aggregation Window (Seconds)", 10, 300, 60, help="Time to wait to group trades together for hedging analysis.")

# --- Session State for Bot Process ---
import threading
from bot import BotEngine

# --- Session State for Bot ---
if 'bot' not in st.session_state:
    st.session_state.bot = None
if 'bot_thread' not in st.session_state:
    st.session_state.bot_thread = None

def is_bot_running():
    running = st.session_state.bot is not None and st.session_state.bot.running
    alive = st.session_state.bot_thread is not None and st.session_state.bot_thread.is_alive()
    return running and alive

# --- Controls ---
col1, col2 = st.columns(2)

with col1:
    if is_bot_running():
        st.success("✅ Bot is RUNNING")
        if st.button("🛑 Stop Bot"):
            st.session_state.bot.stop()
            st.session_state.bot_thread.join(timeout=1)
            st.session_state.bot = None
            st.rerun()
    else:
        st.warning("Bot is STOPPED")
        if st.button("🚀 Start Bot"):
            if not target_address or not funder_address or not private_key:
                st.error("Please fill in configuration (including secrets).")
            else:
                try:
                    # Initialize Engine
                    engine = BotEngine(
                        target=target_address,
                        funder=funder_address,
                        key=private_key,
                        sig_type=signature_type,
                        amount=bet_amount,
                        dry_run=dry_run,
                        interval=10,
                        window=window_choice
                    )
                    
                    st.session_state.bot = engine
                    st.session_state.bot_thread = threading.Thread(target=engine.run, daemon=True)
                    st.session_state.bot_thread.start()
                    
                    st.success("Bot thread launched!")
                    time.sleep(0.5)
                    st.rerun()
                except Exception as e:
                    st.error(f"Failed to launch bot: {e}")


# --- Logs Display ---
st.divider()
col_l, col_r = st.columns([3, 1])
with col_l:
    st.subheader("📜 Live Bot Logs")
with col_r:
    if st.button("🔄 Refresh Now"):
        st.rerun()

if st.session_state.bot is not None:
    # Check for errors
    if st.session_state.bot.error:
        st.error(f"🛑 Bot Error: {st.session_state.bot.error}")
    
    # Check if thread died but bot thinks it's running
    if st.session_state.bot.running and not st.session_state.bot_thread.is_alive():
        st.error("⚠️ Bot thread died unexpectedly!")

    # Native log access
    recent_logs = "\n".join(st.session_state.bot.logs)
    if recent_logs:
        st.code(recent_logs, language="text")
    else:
        st.info("Bot is initializing... waiting for first log entry.")
    
    if is_bot_running():
        st.info("🔄 Auto-refreshing every 3 seconds...")
        time.sleep(3)
        st.rerun()
else:
    st.info("Start the bot to see logs here.")

# --- Manual Checks ---
with st.expander("🛠️ Manual Tools (Debug)"):
    if st.button("Check Target Now (One-off)"):
        trades = get_recent_active_trades(target_address)
        st.write(f"Found {len(trades)} recent valid trades.")
        if trades:
            st.json(trades[0])
