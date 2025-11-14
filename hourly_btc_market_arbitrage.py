#!/usr/bin/env python3
"""
===============================================================================
MULTI-EXCHANGE BTC ARBITRAGE MONITOR
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file continuously monitors Bitcoin hourly "Up or Down" markets across multiple
exchanges to find arbitrage opportunities. It's your cross-exchange watchdog that:
• Tracks BTC hourly markets on Polymarket and Limitless exchanges
• Monitors prices in real-time (every few seconds)
• Logs all data to CSV for analysis
• Calculates arbitrage opportunities and price differences
• Automatically switches to new markets when old ones expire
• Compares prices across exchanges for trading opportunities

WHO USES THIS:
-------------
• Arbitrage traders looking for price differences
• Market analysts studying BTC prediction markets
• Automated trading systems (as data source)
• Researchers studying market efficiency
• Multi-exchange strategists

HOW TO USE:
----------
python hourly_btc_market_logger.py                    # Start with default 5s interval
python hourly_btc_market_logger.py 10                 # Custom 10 second interval
Data is saved to: Hourly_BTC_market_data.csv

EXAMPLE:
-------
1. Run the logger: python hourly_btc_market_logger.py
2. It finds the current BTC hourly market on all exchanges
3. Monitors prices from Polymarket and Limitless
4. Logs arbitrage opportunities to CSV
5. Automatically moves to next market when current expires

OUTPUT FORMAT:
--------------
CSV includes: timestamp, expiry, strike prices, bid/ask prices from both exchanges,
arbitrage percentages, and trading opportunities

EXCHANGE INTEGRATION:
--------------------
• Polymarket: Uses gamma API for market data
• Limitless: Uses Limitless API for price comparison
• Future: Easy to add more exchanges

NOTE:
-----
This is a monitoring/logging tool only. It doesn't place trades.
For actual trading, use the CLI system with cli.py
===============================================================================
"""
import os
import re
import csv
import time
import json
import subprocess
import argparse
from datetime import datetime, timezone
from typing import Optional, Dict, List, Tuple, Set
from pathlib import Path
from urllib.parse import urlparse
import concurrent.futures
import requests
from shared.utils import generate_btc_hourly_slug, is_bitcoin_hourly_market
try:
    import socketio
    SOCKETIO_AVAILABLE = True
except ImportError:
    SOCKETIO_AVAILABLE = False
    print("[WARN] python-socketio not available, WebSocket fallback disabled")

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Configuration
CSV_FILE = "hourly_BTC_market_arbitrage.csv"
# Poll interval can be set via environment variable POLL_INTERVAL_MS (in milliseconds) or POLL_INTERVAL (in seconds)
# Default: 2 seconds (2000ms)
POLL_INTERVAL_MS = int(os.getenv('POLL_INTERVAL_MS', '500'))
POLL_INTERVAL = float(os.getenv('POLL_INTERVAL', str(POLL_INTERVAL_MS / 1000.0)))  # Convert ms to seconds if needed
DEBUG = os.getenv('DEBUG', 'false').lower() == 'true'

# Trading configuration
target_sure_profit = 0.0  # Default to 0% (disabled)
usdc_worth_purchase = 0.0  # Default to $0 (disabled)
traded_markets = set()  # Track which markets we've already traded

# Market data cache
market_data_cache = {}

def fetch_polymarket_token_ids(market_id: str):
    """Fetch token IDs for a given Polymarket market ID using the CLI."""
    try:
        # Run the poly CLI command to get market info
        result = subprocess.run(
            ["./poly", "--exchange", "polymarket", "get-market", "--market-id", market_id],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode != 0:
            print(f"[ERROR] Failed to fetch market {market_id}: {result.stderr}")
            return None
            
        # Parse the output to extract token IDs
        output = result.stdout
        yes_token = None
        no_token = None
        
        # Look for token IDs in the output
        for line in output.split('\n'):
            if 'YES Token ID' in line:
                yes_token = line.split(':')[-1].strip()
            elif 'NO Token ID' in line:
                no_token = line.split(':')[-1].strip()
        
        if yes_token and no_token:
            return {
                'yes': yes_token,
                'no': no_token
            }
        else:
            print(f"[WARNING] Could not parse token IDs from market {market_id} output")
            return None
            
    except Exception as e:
        print(f"[ERROR] Error fetching token IDs for market {market_id}: {str(e)}")
        return None

def get_market_data(market_id: str):
    """Get market data from cache or fetch it if not available.
    
    This function ensures we have all necessary market data cached and ready for trading.
    It's called automatically when a new market is detected.
    """
    if market_id in market_data_cache:
        return market_data_cache[market_id]
    
    print(f"[INFO] Preparing market data for trading: {market_id}")
    market_data = fetch_polymarket_token_ids(market_id)
    
    if market_data:
        market_data_cache[market_id] = market_data
        print(f"[READY] Market {market_id} is ready for trading")
        print(f"[DEBUG] YES Token: {market_data['yes'][:10]}...")
        print(f"[DEBUG] NO Token: {market_data['no'][:10]}...")
    else:
        print(f"[WARNING] Failed to prepare market {market_id} for trading")
    
    return market_data


# preload_all_market_data has been removed as we now fetch market data on demand

# Track last seen market expiry to detect new markets
last_seen_expiry = None

# Cache BTC start-of-hour prices to avoid repeated external calls
btc_start_price_cache = {}

# WebSocket client and cache for Limitless
socket_client = None
subscribed_addresses = set()
address_to_latest = {}
slug_to_address = {}


def extract_limitless_strike(title: str) -> Optional[float]:
    """Extract strike price from Limitless title.
    Example: "$BTC above $109979.22 on Oct 31; 10:00 UTC?"
    """
    match = re.search(r'above \$(\d+[\d,]*(?:\.\d+)?)', title)
    if match:
        return float(match.group(1).replace(',', ''))
    return None


def extract_polymarket_strike(title: str) -> Optional[float]:
    """Extract strike price from Polymarket title.
    Try to find a number inside the title, possibly preceded by $ or nearby 'BTC'
    """
    # Try $ followed by number
    match = re.search(r'\$(\d+[\d,]*(?:\.\d+)?)', title)
    if match:
        return float(match.group(1).replace(',', ''))
    
    # Last number in string
    matches = list(re.finditer(r'(\d+[\d,]*(?:\.\d+)?)', title))
    if matches:
        last_match = matches[-1]
        return float(last_match.group(1).replace(',', ''))
    
    return None


def seconds_left(expiry_iso: str) -> int:
    """Calculate seconds remaining until expiry."""
    expiry = datetime.fromisoformat(expiry_iso.replace('Z', '+00:00'))
    now = datetime.now(timezone.utc)
    diff = (expiry - now).total_seconds()
    return max(0, int(diff))


def fetch_btc_usd_price_at(timestamp_ms: int) -> Optional[float]:
    """Fetch BTC/USD price from Binance API at a specific timestamp.
    Gets the open price of the 1-hour candle that starts at timestamp_ms.
    """
    start_time = timestamp_ms
    end_time = start_time + 3600000  # 1 hour later
    
    url = f"https://api.binance.com/api/v3/klines"
    params = {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "startTime": start_time,
        "endTime": end_time,
        "limit": 1
    }
    
    try:
        response = requests.get(url, params=params, timeout=12)
        response.raise_for_status()
        klines = response.json()
        
        if not klines or not klines[0] or len(klines[0]) < 2:
            return None
        
        # Return the open price (second element in the kline array)
        open_price = float(klines[0][1])
        if not (open_price and open_price > 0):
            return None
        
        return open_price
    except Exception:
        return None


def get_polymarket_effective_strike(expiry_iso: str) -> Optional[float]:
    """Get Polymarket effective strike by fetching BTC price at hour start."""
    expiry_dt = datetime.fromisoformat(expiry_iso.replace('Z', '+00:00'))
    hour_start_ms = int((expiry_dt.timestamp() - 3600) * 1000)
    key = str(hour_start_ms)
    
    if key in btc_start_price_cache:
        return btc_start_price_cache[key]
    
    price = fetch_btc_usd_price_at(hour_start_ms)
    if price is not None:
        btc_start_price_cache[key] = price
    
    return price


def ensure_csv_header():
    """Create CSV file with header if it doesn't exist."""
    if not Path(CSV_FILE).exists():
        header = "timestamp,expiry,pm_strike,lm_strike,pm_seconds_left,lm_seconds_left,pm_yes_bid,pm_yes_ask,pm_no_bid,pm_no_ask,lm_yes_bid,lm_yes_ask,lm_no_bid,lm_no_ask,sure_profit,risky_profit,sure_exit_profit,risky_exit_profit\n"
        with open(CSV_FILE, 'w', encoding='utf-8') as f:
            f.write(header)


def log_market_marker(expiry: str, pm_strike: float, lm_strike: float):
    """Log a NEW_MARKET marker row."""
    global last_seen_expiry
    timestamp = datetime.now(timezone.utc).isoformat()
    
    row = [
        "NEW_MARKET",
        expiry,
        str(round(pm_strike)),
        str(round(lm_strike)),
        "NEW_MARKET_STARTED",
        "", "", "", "", "", "", "", "", "", "", "", ""
    ]
    
    with open(CSV_FILE, 'a', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(row)
    
    print(f"[NEW MARKET] Expiry: {expiry}, Strikes: PM={pm_strike}, LM={lm_strike}")


def get_polymarket_token_ids(market_id: str) -> tuple[str, str]:
    """Get the token IDs for a given Polymarket market ID."""
    market_data = get_market_data(market_id)
    if not market_data or 'yes' not in market_data or 'no' not in market_data:
        raise ValueError(f"Could not get valid token IDs for market ID: {market_id}")
    return market_data["yes"], market_data["no"]


def execute_trades(pm_market_id: str, lm_slug: str, pm_is_lower: bool, usdc_amount: float):
    """Execute trades on both exchanges in parallel."""
    if not pm_market_id or not lm_slug:
        print("[ERROR] Missing market IDs for trading")
        return False, "Missing market IDs"
    
    market_key = f"{pm_market_id}_{lm_slug}"
    if market_key in traded_markets:
        return False, "Already traded this market"
    
    try:
        # Get the actual token IDs for this market
        pm_yes_token, pm_no_token = get_polymarket_token_ids(pm_market_id)
        print(f"[DEBUG] Using token IDs - YES: {pm_yes_token[:10]}..., NO: {pm_no_token[:10]}...")
        
        # Prepare commands
        if pm_is_lower:
            # Buy YES on Polymarket, NO on Limitless
            pm_cmd = [
                "./poly", "--exchange", "polymarket", "place-market",
                "--token-id", pm_yes_token,
                "--usdc-amount", f"{usdc_amount}",
                "--side", "BUY",
                "--yes"  # Skip confirmation prompt
            ]
            lm_cmd = [
                "./poly", "--exchange", "limitless", "place-market",
                "--market-slug", f"{lm_slug}",
                "--usdc", f"{usdc_amount}",
                "--side", "BUY",
                "--share-type", "NO",
                "--yes"  # Skip confirmation prompt
            ]
        else:
            # Buy NO on Polymarket, YES on Limitless
            pm_cmd = [
                "./poly", "--exchange", "polymarket", "place-market",
                "--token-id", pm_no_token,
                "--usdc-amount", f"{usdc_amount}",
                "--side", "BUY",
                "--yes"  # Skip confirmation prompt
            ]
            lm_cmd = [
                "./poly", "--exchange", "limitless", "place-market",
                "--market-slug", f"{lm_slug}",
                "--usdc", f"{usdc_amount}",
                "--side", "BUY",
                "--share-type", "YES",
                "--yes"  # Skip confirmation prompt
            ]
    except Exception as e:
        error_msg = f"Failed to prepare trade commands: {str(e)}"
        print(f"[ERROR] {error_msg}")
        return False, error_msg
    
    results = []
    
    def run_command(cmd, name):
        try:
            print(f"[DEBUG] Executing {name} command: {' '.join(cmd)}")
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)  # Increased timeout to 60s
            success = result.returncode == 0
            message = result.stdout.strip() or result.stderr.strip()
            print(f"[DEBUG] {name} command result - Success: {success}, Message: {message}")
            return {"success": success, "message": message, "exchange": name}
        except subprocess.TimeoutExpired:
            error_msg = f"Command timed out after 60 seconds"
            print(f"[ERROR] {error_msg}")
            return {"success": False, "message": error_msg, "exchange": name}
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            print(f"[ERROR] {error_msg}")
            return {"success": False, "message": error_msg, "exchange": name}
    
    # Run both commands in parallel
    with concurrent.futures.ThreadPoolExecutor() as executor:
        pm_future = executor.submit(run_command, pm_cmd, "Polymarket")
        lm_future = executor.submit(run_command, lm_cmd, "Limitless")
        
        for future in concurrent.futures.as_completed([pm_future, lm_future]):
            results.append(future.result())
    
    # Check results
    success = all(r["success"] for r in results)
    message = "; ".join(f"{r['exchange']}: {'OK' if r['success'] else r['message']}" for r in results)
    
    if success:
        traded_markets.add(market_key)
        print(f"[TRADE SUCCESS] {message}")
    else:
        print(f"[TRADE FAILED] {message}")
    
    return success, message


def log_arb_row(expiry: str, pm_strike: float, lm_strike: float,
                pm_sec: int, lm_sec: int,
                pm_yes_bid: Optional[float], pm_yes_ask: Optional[float],
                pm_no_bid: Optional[float], pm_no_ask: Optional[float],
                lm_yes_bid: Optional[float], lm_yes_ask: Optional[float],
                lm_no_bid: Optional[float], lm_no_ask: Optional[float],
                sure_profit: Optional[float], risky_profit: Optional[float],
                sure_exit_profit: Optional[float], risky_exit_profit: Optional[float],
                pm_market_id: Optional[str] = None, lm_slug: Optional[str] = None, pm_is_lower: bool = None):
    """Log an arbitrage data row and trigger trades if conditions are met.
    
    Args:
        pm_market_id: Polymarket market ID (optional, for trading)
        lm_slug: Limitless market slug (optional, for trading)
    """
    timestamp = datetime.now(timezone.utc).isoformat()
    
    # Format: strike prices as integers, bid/ask as 3 decimals, profits as 1 decimal
    row = [
        timestamp,
        expiry,
        str(round(pm_strike)),
        str(round(lm_strike)),
        str(pm_sec),
        str(lm_sec),
        f"{pm_yes_bid:.3f}" if pm_yes_bid is not None else "",
        f"{pm_yes_ask:.3f}" if pm_yes_ask is not None else "",
        f"{pm_no_bid:.3f}" if pm_no_bid is not None else "",
        f"{pm_no_ask:.3f}" if pm_no_ask is not None else "",
        f"{lm_yes_bid:.3f}" if lm_yes_bid is not None else "",
        f"{lm_yes_ask:.3f}" if lm_yes_ask is not None else "",
        f"{lm_no_bid:.3f}" if lm_no_bid is not None else "",
        f"{lm_no_ask:.3f}" if lm_no_ask is not None else "",
        f"{sure_profit:.1f}" if sure_profit is not None else "",
        f"{risky_profit:.1f}" if risky_profit is not None else "",
        f"{sure_exit_profit:.1f}" if sure_exit_profit is not None else "",
        f"{risky_exit_profit:.1f}" if risky_exit_profit is not None else ""
    ]
    
    with open(CSV_FILE, 'a', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(row)
    
    print(f"[ARBITRAGE] {','.join(row)}")
    
    # Check if we should trade
    if (target_sure_profit > 0 and usdc_worth_purchase > 0 and 
        sure_profit is not None and sure_profit >= target_sure_profit and
        pm_market_id and lm_slug):
        
        # Determine which market has the lower strike price
        pm_is_lower = pm_strike < lm_strike if pm_strike and lm_strike else False
        
        # Execute trades in a separate thread to avoid blocking
        import threading
        trade_thread = threading.Thread(
            target=execute_trades,
            args=(pm_market_id, lm_slug, pm_is_lower, usdc_worth_purchase)
        )
        trade_thread.daemon = True
        trade_thread.start()


def polymarket_slug_for_current_hour_et(now=None):
    """Generate Polymarket slug for current hour in ET timezone."""
    return generate_btc_hourly_slug(now)


def discover_polymarket_via_subgraph():
    """Discover Polymarket markets via GraphQL subgraph (if configured)."""
    subgraph_url = os.getenv('POLYMARKET_SUBGRAPH_URL', '')
    if not subgraph_url:
        return []
    
    query = """
    query BTCUpDownHourly {
      markets(first: 50, orderBy: endDate, orderDirection: asc, where: {
        title_contains_nocase: "bitcoin",
      }) {
        id
        title
        endDate
      }
    }
    """
    
    try:
        response = requests.post(subgraph_url, json={'query': query}, timeout=10)
        response.raise_for_status()
        data = response.json()
        items = data.get('data', {}).get('markets', [])
        
        # Filter for "up or down" and hourly pattern
        filtered = [
            item for item in items
            if re.search(r'up\s*or\s*down', item.get('title', ''), re.I) and
            re.search(r'(am|pm|:\d{2})', item.get('title', ''), re.I)
        ]
        
        return [
            {
                'venue': 'polymarket',
                'marketId': m['id'],
                'title': m['title'],
                'expiryISO': m['endDate'],
                'underlier': 'BTC',
                'yes': {},
                'no': {}
            }
            for m in filtered
        ]
    except Exception:
        return []


def is_bitcoin_up_down_hourly(title_or_question: str) -> bool:
    """Check if title matches Bitcoin Up/Down hourly pattern."""
    return is_bitcoin_hourly_market(title_or_question)


def discover_polymarket_hourly_btc():
    """Discover Polymarket hourly BTC markets."""
    # Try subgraph first
    via_subgraph = discover_polymarket_via_subgraph()
    if via_subgraph:
        return via_subgraph
    
    # Fallback to CLOB API
    url = "https://clob.polymarket.com/markets"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        items = data if isinstance(data, list) else data.get('data', data.get('markets', []))
        filtered = [
            item for item in items
            if is_bitcoin_up_down_hourly(item.get('title', '') or item.get('question', ''))
        ]
        
        return [
            {
                'venue': 'polymarket',
                'marketId': m['id'],
                'title': m.get('title') or m.get('question') or m['id'],
                'strike': None,
                'expiryISO': m.get('endDate') or m.get('closeTime') or datetime.now(timezone.utc).isoformat(),
                'underlier': 'BTC',
                'yes': {},
                'no': {}
            }
            for m in filtered
        ]
    except Exception as e:
        if DEBUG:
            print(f"[ERROR] Polymarket discovery failed: {e}")
        return []


def discover_limitless_current_hour_btc():
    """Discover active Limitless BTC markets."""
    try:
        url = "https://api.limitless.exchange/markets/active"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        markets = data.get('data', [])
        # Filter for BTC "above" markets that are active
        btc_markets = [
            m for m in markets
            if 'dollarbtc-above' in m.get('slug', '') and
            'BTC' in m.get('title', '') and
            'above' in m.get('title', '') and
            not m.get('expired', False)
        ]
        
        return [
            {
                'address': m.get('address') or m.get('conditionId') or '',
                'title': m.get('title'),
                'endDate': m.get('expirationDate'),
                'slug': m.get('slug')
            }
            for m in btc_markets
        ]
    except Exception as e:
        if DEBUG:
            print(f"[ERROR] Limitless discovery failed: {e}")
        return []


def extract_slug_from_url(url: str) -> Optional[str]:
    """Extract slug from Polymarket URL."""
    try:
        parsed = urlparse(url)
        parts = [p for p in parsed.path.split('/') if p]
        idx = next((i for i, p in enumerate(parts) if p in ['event', 'market', 'events', 'markets']), -1)
        if idx >= 0 and idx + 1 < len(parts):
            return parts[idx + 1]
        return parts[-1] if parts else None
    except Exception:
        return None


def fetch_gamma_market_by_slug_url(url: str):
    """Fetch Polymarket market via Gamma API."""
    slug = extract_slug_from_url(url)
    if not slug:
        return None
    
    endpoints = [
        f"https://gamma-api.polymarket.com/markets/slug/{slug}",
        f"https://gamma-api.polymarket.com/events/slug/{slug}",
    ]
    
    for ep in endpoints:
        try:
            response = requests.get(ep, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if not data:
                continue
            
            # markets/slug may return the market directly
            if data.get('id'):
                return {
                    'id': data['id'],
                    'slug': data.get('slug'),
                    'title': data.get('title'),
                    'question': data.get('question'),
                    'endDate': data.get('endDate')
                }
            
            # events/slug may return an event with markets array
            if isinstance(data.get('markets'), list) and data['markets']:
                m = data['markets'][0]
                if m.get('id'):
                    return {
                        'id': m['id'],
                        'slug': m.get('slug'),
                        'title': m.get('title'),
                        'question': m.get('question'),
                        'endDate': m.get('endDate')
                    }
        except Exception:
            continue
    
    return None


def parse_maybe_array(input_data):
    """Parse input that might be an array or JSON string."""
    if isinstance(input_data, list):
        return input_data
    if isinstance(input_data, str):
        try:
            arr = json.loads(input_data)
            return arr if isinstance(arr, list) else None
        except Exception:
            return None
    return None


def get_clob_token_ids(market_id: str, maybe_slug: Optional[str] = None):
    """Get CLOB token IDs for a Polymarket market."""
    headers = {"User-Agent": "HourlyMarketArbitrage/0.1 (+github.com)"}
    
    # Try by numeric id
    try:
        url = f"https://gamma-api.polymarket.com/markets/{market_id}"
        response = requests.get(url, timeout=10, headers=headers)
        response.raise_for_status()
        data = response.json()
        arr = parse_maybe_array(data.get('clobTokenIds'))
        if arr and len(arr) >= 2:
            return arr
    except Exception:
        pass
    
    # Try by slug if provided
    if maybe_slug:
        try:
            url = f"https://gamma-api.polymarket.com/markets/slug/{maybe_slug}"
            response = requests.get(url, timeout=10, headers=headers)
            response.raise_for_status()
            data = response.json()
            arr = parse_maybe_array(data.get('clobTokenIds'))
            if arr and len(arr) >= 2:
                return arr
        except Exception:
            pass
    
    return None


def to_level(level_data):
    """Convert orderbook level to price/size tuple."""
    if not level_data or not isinstance(level_data.get('price'), str) or not isinstance(level_data.get('size'), str):
        return None
    
    try:
        price_num = float(level_data['price'])
        size_num = float(level_data['size'])
        
        if not (price_num > 0 and size_num > 0):
            return None
        
        # Convert price if > 1 (divide by 100)
        price = price_num / 100 if price_num > 1 else price_num
        return {'price': price, 'size': size_num}
    except Exception:
        return None


def fetch_book_by_token_id(token_id: str):
    """Fetch orderbook for a Polymarket token."""
    url = f"https://clob.polymarket.com/book?token_id={token_id}"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        book = response.json()
        
        bids = [to_level(b) for b in (book.get('bids') or [])]
        asks = [to_level(a) for a in (book.get('asks') or [])]
        
        bids = [b for b in bids if b]
        asks = [a for a in asks if a]
        
        best_bid = max(bids, key=lambda x: x['price']) if bids else None
        best_ask = min(asks, key=lambda x: x['price']) if asks else None
        
        return {'bid': best_bid, 'ask': best_ask}
    except Exception:
        return {'bid': None, 'ask': None}


def fetch_polymarket_top_of_book(market):
    """Fetch top of book for a Polymarket market."""
    tokens = get_clob_token_ids(market['marketId'])
    if not tokens or len(tokens) < 2:
        return market
    
    up_token, down_token = tokens[0], tokens[1]
    up_book = fetch_book_by_token_id(up_token)
    down_book = fetch_book_by_token_id(down_token)
    
    return {
        **market,
        'yes': {'bestBid': up_book['bid'], 'bestAsk': up_book['ask']},
        'no': {'bestBid': down_book['bid'], 'bestAsk': down_book['ask']}
    }


def ensure_socket():
    """Ensure WebSocket client is initialized for Limitless."""
    global socket_client
    
    if socket_client is not None and socket_client.connected:
        return socket_client
    
    if not SOCKETIO_AVAILABLE:
        return None
    
    try:
        if socket_client is not None:
            try:
                socket_client.disconnect()
            except Exception:
                pass
        
        socket_client = socketio.Client()
        
        @socket_client.on('connect')
        def on_connect():
            if subscribed_addresses:
                try:
                    socket_client.emit('subscribe_market_prices', {
                        'marketAddresses': list(subscribed_addresses)
                    })
                except Exception:
                    pass
        
        @socket_client.on('newPriceData')
        def on_new_price_data(data):
            try:
                updated = data.get('updatedPrices')
                addr = data.get('marketAddress') or data.get('address')
                if not addr or not updated:
                    return
                
                yes = None
                no = None
                
                if updated.get('yes') is not None:
                    yes = float(updated['yes'])
                elif updated.get('yesBid') is not None or updated.get('yesAsk') is not None:
                    yes = float(updated.get('yesAsk') or updated.get('yesBid'))
                
                if updated.get('no') is not None:
                    no = float(updated['no'])
                elif updated.get('noBid') is not None or updated.get('noAsk') is not None:
                    no = float(updated.get('noAsk') or updated.get('noBid'))
                
                if yes is not None or no is not None:
                    address_to_latest[addr] = {'yes': yes, 'no': no}
            except Exception:
                pass
        
        # Try to connect, but don't block if it fails
        try:
            socket_client.connect('wss://ws.limitless.exchange/markets', transports=['websocket'], wait_timeout=5)
        except Exception:
            # Connection failed, but we can still use polling
            pass
        
        return socket_client if socket_client.connected else None
    except Exception:
        return None


def subscribe_limitless_address(address: str, slug: str):
    """Subscribe to Limitless market prices via WebSocket."""
    if not address:
        return
    
    if slug:
        slug_to_address[slug] = address
    
    if address in subscribed_addresses:
        return
    
    subscribed_addresses.add(address)
    
    socket = ensure_socket()
    if socket and socket.connected:
        try:
            socket.emit('subscribe_market_prices', {'marketAddresses': [address]})
        except Exception:
            # WebSocket failed, but we'll use orderbook API instead
            pass


def get_latest_limitless_by_slug(slug: str):
    """Get latest Limitless price data by slug."""
    addr = slug_to_address.get(slug)
    if not addr:
        return None
    return address_to_latest.get(addr)


def fetch_limitless_orderbook_best(slug: str):
    """Fetch Limitless orderbook best bid/ask."""
    try:
        url = f"https://api.limitless.exchange/markets/{slug}/orderbook"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        bids = data.get('bids', [])
        asks = data.get('asks', [])
        
        best_bid = float(bids[0]['price']) if bids else None
        best_ask = float(asks[0]['price']) if asks else None
        
        # Limitless orderbook is for YES token
        yes_bid = best_bid if best_bid is not None and not (best_bid != best_bid) else None
        yes_ask = best_ask if best_ask is not None and not (best_ask != best_ask) else None
        
        if yes_bid is not None or yes_ask is not None:
            final_yes_bid = yes_bid if yes_bid is not None else yes_ask
            final_yes_ask = yes_ask if yes_ask is not None else yes_bid
            
            return {
                'yesBid': final_yes_bid,
                'yesAsk': final_yes_ask,
                'noBid': 1 - final_yes_ask if final_yes_ask is not None else None,
                'noAsk': 1 - final_yes_bid if final_yes_bid is not None else None
            }
        
        return None
    except Exception:
        return None


def initialize_last_seen_expiry():
    """Load last seen expiry from CSV file."""
    global last_seen_expiry
    
    if not Path(CSV_FILE).exists():
        return
    
    try:
        with open(CSV_FILE, 'r', encoding='utf-8') as f:
            lines = f.read().strip().split('\n')
        
        # Start from the end and work backwards
        for i in range(len(lines) - 1, -1, -1):
            line = lines[i]
            if not line or line.startswith('NEW_MARKET') or line.startswith('timestamp'):
                continue
            
            parts = line.split(',')
            if len(parts) >= 18 and parts[0] and parts[0] != 'NEW_MARKET':
                expiry = parts[1]
                if expiry:
                    last_seen_expiry = expiry
                    if DEBUG:
                        print(f"[init] Loaded last seen expiry: {expiry}")
                    return
    except Exception as e:
        if DEBUG:
            print(f"[init] Failed to load last expiry: {e}")


def fetch_all_and_log_arb():
    """Main function to discover markets, fetch prices, and log arbitrage data."""
    global last_seen_expiry
    
    import concurrent.futures
    
    # Discover markets concurrently
    with concurrent.futures.ThreadPoolExecutor() as executor:
        poly_future = executor.submit(discover_polymarket_hourly_btc)
        limit_future = executor.submit(discover_limitless_current_hour_btc)
        
        try:
            polys = poly_future.result()
        except Exception as e:
            print(f"[ERROR] Polymarket discovery failed: {e}")
            polys = []
        
        try:
            limits = limit_future.result()
        except Exception as e:
            print(f"[ERROR] Limitless discovery failed: {e}")
            limits = []
    
    if not polys and not limits:
        print(f"[INFO] No markets discovered at {datetime.now(timezone.utc).isoformat()}")
    
    # Add Polymarket current hour market if discovery found nothing
    poly_raw = list(polys)
    if not polys:
        poly_slug = polymarket_slug_for_current_hour_et()
        poly_url = f"https://polymarket.com/event/{poly_slug}"
        if DEBUG:
            print(f"[adding poly] slug={poly_slug}")
        
        poly_market = fetch_gamma_market_by_slug_url(poly_url)
        if poly_market and poly_market.get('id'):
            poly_raw.append({
                'venue': 'polymarket',
                'marketId': poly_market['id'],
                'title': poly_market.get('title') or poly_market.get('question') or poly_market['id'],
                'expiryISO': poly_market.get('endDate') or datetime.now(timezone.utc).isoformat(),
                'underlier': 'BTC',
                'yes': {},
                'no': {}
            })
            if DEBUG:
                print(f"[added poly] id={poly_market['id']}")
    
    if DEBUG:
        print(f"[discover] polymarket={len(poly_raw)}, limitless={len(limits)}")
    
    # Build enriched markets (fetch book/prices) for Polymarket
    poly_markets = []
    for m in poly_raw:
        try:
            m_full = fetch_polymarket_top_of_book(m)
            derived_strike = get_polymarket_effective_strike(m_full['expiryISO'])
            strike = derived_strike if derived_strike is not None else extract_polymarket_strike(m_full['title'])
            
            if DEBUG:
                pm_yes = m_full.get('yes', {})
                pm_no = m_full.get('no', {})
                yes_ask = pm_yes.get('bestAsk', {}).get('price') if pm_yes.get('bestAsk') else None
                no_ask = pm_no.get('bestAsk', {}).get('price') if pm_no.get('bestAsk') else None
                print(f"[pm] id={m_full['marketId']} expiry={m_full['expiryISO']} strike={strike} yesAsk={yes_ask} noAsk={no_ask}")
            
            m_full['strike'] = strike
            poly_markets.append(m_full)
        except Exception as e:
            if DEBUG:
                print(f"[ERROR] Failed to fetch Polymarket book: {e}")
            continue
    
    # Process Limitless markets
    limit_markets = []
    for lm in limits:
        end_date_iso = None
        
        # Try to parse date/time from slug
        slug_match = re.search(r'on-(\w+)-(\d+)-(\d{4})-utc', lm.get('slug', ''))
        if slug_match:
            month_str, day_str, time_str = slug_match.groups()
            month_map = {
                'jan': 0, 'feb': 1, 'mar': 2, 'apr': 3, 'may': 4, 'jun': 5,
                'jul': 6, 'aug': 7, 'sep': 8, 'oct': 9, 'nov': 10, 'dec': 11
            }
            month = month_map.get(month_str.lower())
            day = int(day_str)
            hour = int(time_str[:2])
            minute = int(time_str[2:4])
            
            if month is not None and day and hour is not None:
                year = 2025  # Could be dynamic
                try:
                    parsed = datetime(year, month + 1, day, hour, minute, 0, tzinfo=timezone.utc)
                    end_date_iso = parsed.isoformat()
                    if DEBUG:
                        print(f"[lm-raw] slug={lm['slug']} -> parsed UTC expiry={end_date_iso}")
                except (ValueError, TypeError):
                    end_date_iso = None
        
        if not end_date_iso:
            end_date = lm.get('endDate')
            if end_date:
                if 'T' in end_date:
                    end_date_iso = end_date
                else:
                    try:
                        end_date_iso = datetime.fromisoformat(end_date.replace('Z', '+00:00')).isoformat()
                    except Exception:
                        end_date_iso = end_date
            if DEBUG:
                print(f"[lm-raw] slug={lm.get('slug')} endDate={end_date} -> fallback endDateISO={end_date_iso}")
        
        limit_markets.append({
            **lm,
            'strike': extract_limitless_strike(lm.get('title', '')),
            'endDateISO': end_date_iso
        })
    
    if DEBUG:
        for lm in limit_markets:
            print(f"[lm] slug={lm.get('slug')} expiry={lm.get('endDateISO')} strike={lm.get('strike')}")
    
    # Subscribe for future updates on Limitless
    for lm in limits:
        if lm.get('address') and lm.get('slug'):
            subscribe_limitless_address(lm['address'], lm['slug'])
    
    # For each pair of matching expiry (or closest), log arbitrage
    for pm in poly_markets:
        if not (pm.get('expiryISO') and pm.get('strike') is not None):
            continue
        
        # Find Limitless market with closest expiry (within 2 hours)
        pm_exp = datetime.fromisoformat(pm['expiryISO'].replace('Z', '+00:00')).timestamp() * 1000
        best_lim = None
        min_exp_diff = 1000 * 60 * 120  # 2 hours
        
        for lm in limit_markets:
            lm_end_date = lm.get('endDateISO') or lm.get('endDate')
            if not (lm_end_date and lm.get('strike')):
                continue
            
            try:
                lm_exp = datetime.fromisoformat(lm_end_date.replace('Z', '+00:00')).timestamp() * 1000
                diff = abs(pm_exp - lm_exp)
                if diff < min_exp_diff:
                    min_exp_diff = diff
                    best_lim = lm
            except Exception:
                continue
        
        if not best_lim or best_lim.get('strike') is None or not best_lim.get('endDateISO'):
            print(f"[SKIP] No matching Limitless market for PM={pm['marketId']}, expiry={pm['expiryISO']}, checked {len(limit_markets)} LM markets")
            continue
        
        if DEBUG:
            print(f"[pair] matched: pm={pm['marketId']} vs lm={best_lim.get('slug')}, pmStrike={pm['strike']} lmStrike={best_lim['strike']}, diff={min_exp_diff / 1000 / 60}min")
        
        # Check if this is a new market
        current_expiry = pm['expiryISO']
        if last_seen_expiry != current_expiry:
            log_market_marker(current_expiry, pm['strike'], best_lim['strike'])
            last_seen_expiry = current_expiry
        
        # Get Limitless prices
        lm_orderbook = fetch_limitless_orderbook_best(best_lim['slug'])
        lm_ws_data = get_latest_limitless_by_slug(best_lim['slug'])
        
        # Use previously extracted strike values
        pm_is_lower = pm['strike'] <= best_lim['strike']
        pm_sec = seconds_left(pm['expiryISO'])
        lm_sec = seconds_left(best_lim['endDateISO'])
        
        # Get all bids and asks
        pm_yes = pm.get('yes', {})
        pm_no = pm.get('no', {})
        pm_yes_bid = pm_yes.get('bestBid', {}).get('price') if pm_yes.get('bestBid') else None
        pm_yes_ask = pm_yes.get('bestAsk', {}).get('price') if pm_yes.get('bestAsk') else None
        pm_no_bid = pm_no.get('bestBid', {}).get('price') if pm_no.get('bestBid') else None
        pm_no_ask = pm_no.get('bestAsk', {}).get('price') if pm_no.get('bestAsk') else None
        
        # For Limitless: Always use orderbook for proper bid/ask separation
        lm_yes_bid = None
        lm_yes_ask = None
        lm_no_bid = None
        lm_no_ask = None
        
        if lm_orderbook:
            lm_yes_bid = lm_orderbook.get('yesBid')
            lm_yes_ask = lm_orderbook.get('yesAsk')
            lm_no_bid = lm_orderbook.get('noBid')
            lm_no_ask = lm_orderbook.get('noAsk')
        elif lm_ws_data:
            # Fallback: use WebSocket single prices for both
            lm_yes_bid = lm_ws_data.get('yes')
            lm_yes_ask = lm_ws_data.get('yes')
            lm_no_bid = lm_ws_data.get('no')
            lm_no_ask = lm_ws_data.get('no')
        
        if DEBUG:
            print(f"[calc] pmYesBid={pm_yes_bid} pmYesAsk={pm_yes_ask} pmNoBid={pm_no_bid} pmNoAsk={pm_no_ask} lmYes={lm_yes_ask} lmNo={lm_no_ask}")
        
        # Check if we have all required prices
        if (pm_yes_ask is None or pm_no_ask is None or lm_yes_ask is None or lm_no_ask is None or
            pm_yes_bid is None or pm_no_bid is None):
            missing = []
            if pm_yes_ask is None:
                missing.append('pm_yes_ask')
            if pm_no_ask is None:
                missing.append('pm_no_ask')
            if lm_yes_ask is None:
                missing.append('lm_yes_ask')
            if lm_no_ask is None:
                missing.append('lm_no_ask')
            if pm_yes_bid is None:
                missing.append('pm_yes_bid')
            if pm_no_bid is None:
                missing.append('pm_no_bid')
            print(f"[SKIP] Missing prices: {', '.join(missing)} (PM: {pm['marketId']}, LM: {best_lim.get('slug')})")
            continue
        
        # Calculate profits
        if pm_is_lower:
            sure_profit = (1 - (pm_yes_ask + lm_no_ask)) * 100
            risky_profit = (1 - (lm_yes_ask + pm_no_ask)) * 100
            sure_exit_profit = ((pm_yes_bid + lm_no_bid) - 1) * 100
            risky_exit_profit = ((lm_yes_bid + pm_no_bid) - 1) * 100
        else:
            sure_profit = (1 - (lm_yes_ask + pm_no_ask)) * 100
            risky_profit = (1 - (pm_yes_ask + lm_no_ask)) * 100
            sure_exit_profit = ((lm_yes_bid + pm_no_bid) - 1) * 100
            risky_exit_profit = ((pm_yes_bid + lm_no_bid) - 1) * 100
        
        log_arb_row(
            expiry=pm['expiryISO'],
            pm_strike=pm['strike'],
            lm_strike=best_lim['strike'],
            pm_sec=pm_sec,
            lm_sec=lm_sec,
            pm_yes_bid=pm_yes_bid,
            pm_yes_ask=pm_yes_ask,
            pm_no_bid=pm_no_bid,
            pm_no_ask=pm_no_ask,
            lm_yes_bid=lm_yes_bid,
            lm_yes_ask=lm_yes_ask,
            lm_no_bid=lm_no_bid,
            lm_no_ask=lm_no_ask,
            sure_profit=sure_profit,
            risky_profit=risky_profit,
            sure_exit_profit=sure_exit_profit,
            risky_exit_profit=risky_exit_profit,
            pm_market_id=pm['marketId'],
            lm_slug=best_lim['slug'],
            pm_is_lower=pm_is_lower
        )


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='BTC Hourly Market Arbitrage Bot')
    parser.add_argument('--poll-interval', type=float, default=POLL_INTERVAL,
                        help=f'Polling interval in seconds (default: {POLL_INTERVAL})')
    parser.add_argument('--target-profit', type=float, default=None,
                        help='Target sure profit percentage to trigger trades')
    parser.add_argument('--usdc-amount', type=float, default=None,
                        help='USDC amount to use for each trade')
    
    args = parser.parse_args()
    return args


def schedule_poll():
    """Initialize and start polling loop."""
    global target_sure_profit, usdc_worth_purchase, POLL_INTERVAL
    
    args = parse_arguments()
    POLL_INTERVAL = args.poll_interval
    target_sure_profit = args.target_profit
    usdc_worth_purchase = args.usdc_amount
    
    if target_sure_profit is not None and usdc_worth_purchase is not None:
        print(f"[TRADING ENABLED] Target profit: {target_sure_profit}%, USDC amount: {usdc_worth_purchase}")
    else:
        print("[TRADING DISABLED] Both --target-profit and --usdc-amount must be provided to enable trading")
    
    ensure_csv_header()
    initialize_last_seen_expiry()
    
    print("[INFO] Starting polling loop with interval: {POLL_INTERVAL} seconds")
    print("[INFO] Script is ready to detect and trade on new markets immediately")
    
    # Initial fetch
    fetch_all_and_log_arb()
    
    while True:
        try:
            # Sleep first to avoid tight loops if fetch_all_and_log_arb fails
            time.sleep(POLL_INTERVAL)
            fetch_all_and_log_arb()
        except Exception as e:
            print(f"[ERROR] Error in polling loop: {str(e)}")
            time.sleep(1)  # Prevent tight error loops
            time.sleep(sleep_time)


if __name__ == "__main__":
    try:
        schedule_poll()
    except KeyboardInterrupt:
        print("\n[INFO] Shutting down gracefully...")
    except Exception as e:
        print(f"[FATAL] Unhandled exception: {e}")
        raise

