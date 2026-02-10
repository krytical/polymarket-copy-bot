import time
import logging
import traceback
from collections import defaultdict, deque
from polymarket_api import get_recent_active_trades, get_clob_client, place_bet, get_positions, sanitize
from utils.get_balance import get_my_balance

class TradeAggregator:
    def __init__(self, hedge_threshold=0.8):
        self.hedge_threshold = hedge_threshold
        self.pending_trades = defaultdict(list)

    def add_trades(self, trades):
        count = 0
        for trade in trades:
            condition_id = trade.get('conditionId')
            if condition_id:
                existing_hashes = {t['transactionHash'] for t in self.pending_trades[condition_id]}
                if trade.get('transactionHash') not in existing_hashes:
                    self.pending_trades[condition_id].append(trade)
                    count += 1
        return count

    def analyze(self):
        signals = []
        for condition_id, trades in list(self.pending_trades.items()):
            if not trades: continue
            
            outcomes = {}
            for t in trades:
                if t['side'] == 'BUY':
                    size = float(t.get('size', 0))
                    outcome = str(t.get('outcome', 'unknown'))
                    outcomes[outcome] = outcomes.get(outcome, 0.0) + size
            
            sorted_outcomes = sorted(outcomes.items(), key=lambda x: x[1], reverse=True)
            if not sorted_outcomes: continue
                
            top_outcome, top_size = sorted_outcomes[0]
            hedge_ratio = 0.0
            net_size = top_size
            
            if len(sorted_outcomes) > 1:
                hedge_volume = sum(float(item[1]) for item in sorted_outcomes[1:])
                hedge_ratio = hedge_volume / top_size if top_size > 0 else 0
                net_size = top_size - hedge_volume
            
            if hedge_ratio <= self.hedge_threshold and net_size > 0:
                asset_id = next((t.get('asset') for t in trades if t.get('outcome') == top_outcome), None)
                if asset_id:
                    signals.append({
                        'condition_id': str(condition_id),
                        'outcome': str(top_outcome),
                        'asset_id': str(asset_id),
                        'net_size': float(net_size),
                        'hedge_ratio': float(hedge_ratio)
                    })
            del self.pending_trades[condition_id]
        return signals

class BotEngine:
    def __init__(self, target, funder, key, sig_type, amount, dry_run=True, interval=10, window=60):
        self.target = target
        self.funder = funder
        self.key = key
        self.sig_type = sig_type
        self.amount = amount
        self.dry_run = dry_run
        self.interval = interval
        self.window = window
        
        self.running = False
        self.error = None
        self.balance = 0.0
        self.logs = deque(maxlen=100)
        self.aggregator = TradeAggregator()
        self.logger = logging.getLogger("BotEngine")
        self.logger.setLevel(logging.INFO)

    def log(self, message, level=logging.INFO):
        timestamp = time.strftime("%H:%M:%S")
        formatted = f"{timestamp} - {message}"
        self.logs.append(formatted)
        # Also print to console for direct visibility in the terminal
        print(f"[BOT] {formatted}")
        if level == logging.ERROR:
            self.logger.error(message)
        else:
            self.logger.info(message)

    def run(self):
        try:
            self.running = True
            self.log(f"Bot engine started for {self.target}")
            self.log(f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
            
            client = None
            
            # Initial balance will be fetched after client initialization if not dry run
            # because the new API-only method requires the client.
            self.balance = 0.0

            if not self.dry_run:
                try:
                    client = get_clob_client(self.key, 137, self.sig_type, self.funder)
                    self.log("CLOB Client initialized.")
                    
                    # Fetch initial balance now that we have a client
                    try:
                        self.balance = get_my_balance(client)
                        self.log(f"Current Balance: {self.balance:.2f} USDC")
                    except Exception as e:
                        self.log(f"Initial Balance Check Failed: {sanitize(str(e))}", level=logging.WARNING)
                except Exception as e:
                    self.log(f"Init Failed: {sanitize(str(e))}", level=logging.ERROR)
                    self.error = f"Initialization Error: {str(e)}"
                    self.running = False
                    return

            last_window_time = time.time()
            self.log(f"Entering main loop. Interval: {self.interval}s, Window: {self.window}s")
            
            while self.running:
                try:
                    elapsed = time.time() - last_window_time
                    remaining = max(0, self.window - elapsed)
                    
                    # Count total pending trades in aggregator
                    total_pending = sum(len(trades) for trades in self.aggregator.pending_trades.values())
                    
                    self.log(f"Polling... (Next Analysis in {int(remaining)}s | Pending: {total_pending})")
                    
                    trades = get_recent_active_trades(self.target, limit=20)
                    new_count = self.aggregator.add_trades(trades)
                    if new_count > 0:
                        self.log(f"Found {new_count} new trades.")

                    if elapsed >= self.window:
                        self.log("Analyzing current window...")
                        signals = self.aggregator.analyze()
                        if not signals:
                            # Check if we at least had trades to skip
                            if total_pending > 0:
                                self.log("No actionable signals found (highly hedged or balance).")
                            else:
                                self.log("No activity detected in this window.")
                        
                        for s in signals:
                            self.log(f"SIGNAL: {sanitize(s['outcome'])} (Net: {s['net_size']:.2f})")
                            if self.dry_run:
                                self.log(f"[DRY] Would buy ${self.amount}")
                            else:
                                try:
                                    my_pos = get_positions(self.funder)
                                    if any(p.get('asset') == s['asset_id'] for p in my_pos):
                                        self.log(f"Already in {sanitize(s['outcome'])}. Skipping.")
                                    else:
                                        place_bet(client, s['asset_id'], self.amount)
                                        self.log("Order Placed Successfully!")
                                        # Update balance after placing bet
                                        try:
                                            self.balance = get_my_balance(client)
                                            self.log(f"New Balance: {self.balance:.2f} USDC")
                                        except:
                                            pass
                                except Exception as e:
                                    self.log(f"Order Error: {sanitize(str(e))}", level=logging.ERROR)
                        
                        last_window_time = time.time()
                    
                    # Sleep in small increments
                    for _ in range(self.interval):
                        if not self.running: break
                        time.sleep(1)
                        
                except Exception as e:
                    self.log(f"Loop Error: {sanitize(str(e))}", level=logging.ERROR)
                    self.log(traceback.format_exc(), level=logging.ERROR)
                    time.sleep(self.interval)
            
            self.log("Bot process signaled to stop.")
        except Exception as e:
            self.error = f"Fatal Error: {str(e)}"
            self.log(f"FATAL BOT ERROR: {str(e)}", level=logging.ERROR)
            self.log(traceback.format_exc(), level=logging.ERROR)
        finally:
            self.running = False
            self.log("Bot engine has terminated.")

    def stop(self):
        self.running = False
