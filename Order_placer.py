#!/usr/bin/env python3
"""
Exchange Order Placer - Supports Limitless and Polymarket
Monitors for new hourly BTC markets via WebSocket and places buy orders at $0.10 for both YES and NO

Manual Order Placement:
  # Limitless orders
  python3 limitless_order_placer.py --exchange limitless --side YES --action buy --price 0.10 --quantity 10
  # Polymarket orders
  python3 limitless_order_placer.py --exchange polymarket --side YES --action buy --price 0.10 --quantity 10
"""

import os
import time
import json
import argparse
import requests
import socketio
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Tuple, List
import threading
import re
from urllib.parse import urlparse
from eth_account.messages import encode_defunct, encode_typed_data
from eth_account import Account
from dotenv import load_dotenv

# Try to import pytz for timezone handling
try:
    import pytz
    PYTZ_AVAILABLE = True
except ImportError:
    PYTZ_AVAILABLE = False

# Try to import web3 for blockchain interactions
try:
    from web3 import Web3
    from web3.middleware import geth_poa_middleware
    WEB3_AVAILABLE = True
except ImportError:
    WEB3_AVAILABLE = False

# Try to import Polymarket client (optional)
try:
    from py_clob_client.client import ClobClient
    from py_clob_client.clob_types import OrderArgs, MarketOrderArgs, OrderType
    from py_clob_client.order_builder.constants import BUY, SELL
    POLYMARKET_AVAILABLE = True
except ImportError:
    POLYMARKET_AVAILABLE = False

# Load environment variables
load_dotenv()

# Configuration
API_URL = "https://api.limitless.exchange"
POLYMARKET_HOST = "https://clob.polymarket.com"
PRIVATE_KEY = os.getenv("LIMITLESS_WALLET_PRIVATE_KEY") or os.getenv("PRIVATE_KEY")
POLYMARKET_PRIVATE_KEY = os.getenv("POLYMARKET_PRIVATE_KEY") or os.getenv("PRIVATE_KEY")
POLYMARKET_SIGNER_PRIVATE_KEY = os.getenv("POLYMARKET_SIGNER_PRIVATE_KEY")  # Private key for the signer address (different from MetaMask for POLY_PROXY)
POLYMARKET_PROXY_ADDRESS = os.getenv("POLYMARKET_PROXY_ADDRESS")
POLYMARKET_SIGNATURE_TYPE = int(os.getenv("POLYMARKET_SIGNATURE_TYPE", "1"))  # 1 for POLY_PROXY (MetaMask), 2 for Browser Wallets
POLYMARKET_CHAIN_ID = int(os.getenv("POLYMARKET_CHAIN_ID", "137"))  # 137 for Polygon Mainnet

# Polygon network configuration
POLYGON_RPC_URL = os.getenv("POLYGON_RPC_URL", "https://polygon-rpc.com")  # Public RPC, can use Infura/Alchemy
USDC_CONTRACT_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"  # USDC on Polygon (same as USDC.e on Polygon)
USDC_E_CONTRACT_ADDRESS = os.getenv("USDC_E_CONTRACT_ADDRESS", "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174")  # USDC.e (usually same as USDC on Polygon, but can be configured)
POLYMARKET_EXCHANGE_CONTRACT = os.getenv("POLYMARKET_EXCHANGE_CONTRACT", "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E")  # Polymarket CLOB Exchange

PRICE_CENTS = 10  # $0.10 in cents
PRICE = 0.10  # $0.10 per share (0.1 probability, 10 cents) - decimal format
AMOUNT = 10  # Number of shares to buy (10 shares * $0.10 = $1.00, meets 1 USDC minimum)
USDC_DECIMALS = 1000000  # USDC has 6 decimals
SHARE_DECIMALS = 10 ** 18  # Shares are 18-decimal tokens on Limitless

# Polymarket client (lazy initialization)
polymarket_client: Optional[Any] = None  # ClobClient type when available

# Session state
session_cookie: Optional[str] = None
user_data: Optional[Dict[str, Any]] = None
seen_market_slugs = set()

def current_timestamp() -> str:
    """Return current UTC timestamp with millisecond precision for logging."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def get_wallet_address() -> Optional[str]:
    """Get wallet address from private key"""
    if not PRIVATE_KEY:
        return None
    account = Account.from_key(PRIVATE_KEY)
    return account.address

def get_signing_message() -> str:
    """Get signing message from Limitless API for authentication"""
    try:
        resp = requests.get(f"{API_URL}/auth/signing-message", timeout=10)
        if resp.status_code == 200:
            return resp.text
        raise Exception(f"Failed to get signing message: {resp.status_code}")
    except Exception as e:
        raise Exception(f"Error fetching signing message: {e}")

def authenticate() -> Tuple[str, Dict[str, Any]]:
    """
    Authenticate with Limitless API using EIP-191 message signing.
    Returns (session_cookie, user_data)
    """
    if not PRIVATE_KEY:
        raise Exception("PRIVATE_KEY environment variable not set!")
    
    account = Account.from_key(PRIVATE_KEY)
    address = account.address
    
    # Get signing message from API
    signing_message = get_signing_message()
    
    # Sign the message using EIP-191 (personal_sign)
    # The message should be signed as-is (text), not encoded to hex first
    signed_msg = account.sign_message(encode_defunct(text=signing_message))
    signature = signed_msg.signature.hex()
    
    # Prepare authentication headers
    # Convert signing message to hex format: "0x" + message_bytes.hex()
    signing_message_hex = "0x" + signing_message.encode("utf-8").hex()
    
    # Try signature with 0x prefix (some APIs require it)
    signature_with_prefix = "0x" + signature
    
    headers = {
        "x-account": address,
        "x-signing-message": signing_message_hex,
        "x-signature": signature_with_prefix,  # Include 0x prefix
        "Content-Type": "application/json"
    }
    
    # Authenticate
    resp = requests.post(
        f"{API_URL}/auth/login",
        headers=headers,
        json={"client": "eoa"},
        timeout=15
    )
    
    if resp.status_code == 200:
        session_cookie = resp.cookies.get("limitless_session")
        user_data = resp.json()
        
        if not session_cookie:
            raise Exception("No session cookie received from authentication")
        
        print(f"✓ Authenticated: {address}")
        print(f"  User ID: {user_data.get('id', 'N/A')}")
        print(f"  Fee Rate: {user_data.get('rank', {}).get('feeRateBps', 0)} bps")
        
        return session_cookie, user_data
    else:
        raise Exception(f"Authentication failed: {resp.status_code} - {resp.text}")

def construct_order(
    market_slug: str,
    token_id: str,
    fee_rate_bps: int,
    price: float,
    quantity: int,
    is_buy: bool,
    order_type: str = "GTC"
) -> Dict[str, Any]:
    """
    Construct order payload for Limitless API.
    
    Amounts are scaled by USDC_DECIMALS (1,000,000) since USDC has 6 decimals.
    
    For BUY orders:
    - makerAmount: What you pay in USDC (price * quantity * 1,000,000)
    - takerAmount: What you receive in shares (quantity * 1,000,000)
    - side: 0 (BUY)
    
    For SELL orders:
    - makerAmount: What you sell in shares (quantity * 1,000,000)
    - takerAmount: What you receive in USDC (price * quantity * 1,000,000)
    - side: 1 (SELL)
    
    Note: For FOK orders, Limitless requires takerAmount = 1 (unscaled) for market orders.
    """
    if not user_data:
        raise Exception("Not authenticated - call authenticate() first")
    
    account = Account.from_key(PRIVATE_KEY)
    address = account.address
    
    # Calculate scaled amounts
    # Note: USDC has 6 decimals, shares might be in different units
    # For Limitless, verify if shares are scaled or not
    total_cost_usdc = price * quantity
    
    if is_buy:
        # Infinite slippage for FOK only; GTC must have coherent amounts
        if order_type == "FOK":
            # FOK BUY: price field is USDC amount here; takerAmount = 1
            maker_amount = int(price * USDC_DECIMALS)
            taker_amount = 1
        else:
            # GTC BUY: price is limit per share; quantity is USDC amount to spend
            maker_amount = int(quantity * USDC_DECIMALS)
            # Compute desired shares at limit price
            shares = (quantity / price) if price > 0 else 0.0
            taker_amount = int(shares * SHARE_DECIMALS)
        order_side = 0
    else:
        # SELL
        if order_type == "FOK":
            # FOK SELL: shares for maker, takerAmount = 1
            maker_amount = int(quantity * SHARE_DECIMALS)
            taker_amount = 1
        else:
            # GTC SELL: shares for maker, expected USDC at limit for taker
            maker_amount = int(quantity * SHARE_DECIMALS)
            taker_amount = int(price * quantity * USDC_DECIMALS)
        order_side = 1
    
    # Convert tokenId to uint256 (must be integer, not string)
    try:
        token_id_int = int(token_id) if isinstance(token_id, str) else token_id
    except (ValueError, TypeError):
        raise Exception(f"Invalid tokenId: {token_id}")
    
    # Construct order payload (matching Limitless API structure)
    # Salt includes 24 hour offset as per Limitless API requirements
    salt = int(time.time() * 1000) + (24 * 60 * 60 * 1000)
    
    order_payload = {
        "salt": salt,
        "maker": address,
        "signer": address,
        "taker": "0x0000000000000000000000000000000000000000",  # Open order (0x0)
        "tokenId": str(token_id_int),  # String in payload
        "makerAmount": maker_amount,
        "takerAmount": taker_amount,
        "expiration": "0",  # String "0" in payload (GTC)
        "nonce": 0,
        "feeRateBps": fee_rate_bps,
        "side": order_side,  # 0 = BUY, 1 = SELL (uint8)
        "signatureType": 0  # uint8
    }
    
    return order_payload

def sign_order_eip712(order_payload: Dict[str, Any]) -> str:
    """
    Sign order using EIP-712 typed data with official Limitless domain and types.
    
    Domain: Limitless CTF Exchange contract on Base (chainId: 8453)
    Contract: 0xa4409D988CA2218d956BeEFD3874100F444f0DC3
    
    Note: tokenId and expiration must be integers for signing, even though they're strings in payload.
    """
    account = Account.from_key(PRIVATE_KEY)
    
    # Official Limitless EIP-712 domain (from API documentation)
    domain = {
        "name": "Limitless CTF Exchange",
        "version": "1",
        "chainId": 8453,  # Base mainnet
        "verifyingContract": "0xa4409D988CA2218d956BeEFD3874100F444f0DC3"  # Limitless contract address
    }
    
    # Official EIP-712 types (from API documentation)
    message_types = {
        "Order": [
            {"name": "salt", "type": "uint256"},
            {"name": "maker", "type": "address"},
            {"name": "signer", "type": "address"},
            {"name": "taker", "type": "address"},
            {"name": "tokenId", "type": "uint256"},
            {"name": "makerAmount", "type": "uint256"},
            {"name": "takerAmount", "type": "uint256"},
            {"name": "expiration", "type": "uint256"},
            {"name": "nonce", "type": "uint256"},
            {"name": "feeRateBps", "type": "uint256"},
            {"name": "side", "type": "uint8"},
            {"name": "signatureType", "type": "uint8"},
        ]
    }
    
    try:
        # Convert payload for signing: tokenId and expiration must be integers
        message_data = dict(order_payload)
        message_data['tokenId'] = int(order_payload['tokenId'])
        message_data['expiration'] = int(order_payload['expiration']) if order_payload['expiration'] else 0
        
        # Use encode_typed_data and sign_message (matching the working implementation)
        encoded_message = encode_typed_data(domain, message_types, message_data)
        signed_message = account.sign_message(encoded_message)
        signature = signed_message.signature.hex()
        
        # Ensure signature has 0x prefix
        if not signature.startswith('0x'):
            signature = '0x' + signature
            
        return signature
    except Exception as e:
        print(f"ERROR: EIP-712 signing failed: {e}")
        raise

def place_order(
    market_slug: str,
    token_id: str,
    side: str,  # "YES" or "NO"
    price: float,
    quantity: int,
    is_buy: bool,
    order_type: str = "GTC",  # "GTC" for limit order, "FOK" for market order
    return_details: bool = False,
) -> Optional[Dict[str, Any]]:
    """Place a limit or market order on Limitless Exchange
    
    Args:
        market_slug: Market slug identifier
        token_id: Token ID for YES or NO
        side: "YES" or "NO"
        price: Price per share
        quantity: Number of shares
        is_buy: True for buy, False for sell
        order_type: "GTC" for limit order, "FOK" for market order (default: "GTC")
    """
    if not session_cookie or not user_data:
        raise Exception("Not authenticated - call authenticate() first")
    
    try:
        # Get fee rate from user data
        fee_rate_bps = user_data.get("rank", {}).get("feeRateBps", 0)
        
        # Construct order (pass order_type for FOK handling)
        order_payload = construct_order(market_slug, token_id, fee_rate_bps, price, quantity, is_buy, order_type)
        
        # Sign the order (EIP-712)
        signature = sign_order_eip712(order_payload)
        
        # Prepare final order submission
        # Matching the working implementation format
        # Note: tokenId and expiration are strings in payload, but integers when signing
        # makerAmount and takerAmount remain as integers
        # Build order submission; include price only for GTC
        order_submission = {
            "order": {
                **order_payload,
                "signature": signature,
            },
            "ownerId": user_data["id"],
            "orderType": order_type,
            "marketSlug": market_slug,
        }
        if order_type == "GTC":
            order_submission["order"]["price"] = price
        
        # Debug: Print order payload (remove sensitive data)
        print(f"  📤 Order payload structure:")
        print(f"     - salt: {order_payload['salt']}")
        print(f"     - tokenId: {order_payload['tokenId']}")
        print(f"     - makerAmount: {order_payload['makerAmount']}")
        print(f"     - takerAmount: {order_payload['takerAmount']}")
        print(f"     - side: {order_payload['side']} ({'BUY' if is_buy else 'SELL'})")
        if order_type == "GTC":
            print(f"     - price: {price}")
        # Remove 0x prefix if already present for display
        sig_display = signature[2:] if signature.startswith('0x') else signature
        print(f"     - signature: 0x{sig_display[:10]}...")
        
        # Prepare authenticated headers
        headers = {
            "Content-Type": "application/json",
            "Cookie": f"limitless_session={session_cookie}"
        }
        
        # Submit order
        resp = requests.post(
            f"{API_URL}/orders",
            headers=headers,
            json=order_submission,
            timeout=35
        )
        
        if resp.status_code in [200, 201]:
            result = resp.json()
            action = "BUY" if is_buy else "SELL"
            # Adjust summary to reflect new sizing semantics
            if is_buy:
                value_usdc = price if order_type == "FOK" else quantity
                if order_type == "FOK":
                    print(f"  ✓ {side} {action} market order placed: ${value_usdc:.2f} value (takerAmount=1)")
                else:
                    print(f"  ✓ {side} {action} limit order placed: up to ${value_usdc:.2f} @ ${price:.4f} (takerAmount=1)")
            else:
                shares = quantity
                if order_type == "FOK":
                    print(f"  ✓ {side} {action} market order placed: {shares} share(s) (takerAmount=1)")
                else:
                    print(f"  ✓ {side} {action} limit order placed: {shares} share(s) @ ${price:.4f} (takerAmount=1)")
            
            # Extract and display order ID
            order_id = result.get('orderId') or result.get('id') or result.get('order', {}).get('id')
            if order_id:
                print(f"    Order ID: {order_id}")
                print(f"    To cancel this order, run:")
                print(f"      python3 limitless_order_placer.py --cancel {order_id}")
                
                # Save order ID to a file for reference
                try:
                    orders_file = "limitless_orders.json"
                    orders = []
                    if os.path.exists(orders_file):
                        with open(orders_file, "r") as f:
                            orders = json.load(f)
                    
                    order_record = {
                        "orderId": str(order_id),
                        "marketSlug": market_slug,
                        "side": side,
                        "action": action,
                        "orderType": order_type,
                        "price": price,
                        "quantity": quantity,
                        "timestamp": datetime.now().isoformat()
                    }
                    orders.append(order_record)
                    
                    with open(orders_file, "w") as f:
                        json.dump(orders, f, indent=2)
                except Exception as e:
                    pass  # Silently fail if can't save
            
            if return_details:
                return True, result
            return result
        else:
            print(f"  ✗ {side} order failed: Status {resp.status_code}")
            print(f"    Response: {resp.text}")
            # Try to get more details from error response
            error_messages: List[str] = []
            try:
                error_data = resp.json()
                if "message" in error_data and isinstance(error_data["message"], list):
                    for msg in error_data["message"]:
                        print(f"    Field: {msg.get('field', 'unknown')}, Error: {msg.get('message', 'No message')}")
                        error_messages.append(f"{msg.get('field', 'unknown')}: {msg.get('message', 'No message')}")
                elif isinstance(error_data, dict):
                    error_messages.append(str(error_data))
            except:
                pass
            if return_details:
                return False, {
                    "status": resp.status_code,
                    "response": resp.text,
                    "errors": error_messages,
                }
            return None
            
    except Exception as e:
        print(f"  ✗ Error placing {side} order: {e}")
        if return_details:
            return False, {"error": str(e)}
        return None

def list_orders(market_slug: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """List orders (optionally filtered by market)"""
    if not session_cookie or not user_data:
        raise Exception("Not authenticated - call authenticate() first")
    
    try:
        headers = {
            "Content-Type": "application/json",
            "Cookie": f"limitless_session={session_cookie}"
        }
        
        # Try different possible endpoints
        possible_endpoints = [
            f"{API_URL}/user/orders",
            f"{API_URL}/users/{user_data['id']}/orders",
            f"{API_URL}/me/orders",
            f"{API_URL}/account/orders",
            f"{API_URL}/orders",  # Original - might work with different params
        ]
        
        params = {}
        if market_slug:
            params["marketSlug"] = market_slug
        
        for url in possible_endpoints:
            try:
                resp = requests.get(url, headers=headers, params=params, timeout=15)
                
                if resp.status_code == 200:
                    return resp.json()
                elif resp.status_code == 404:
                    continue  # Try next endpoint
                else:
                    # Got a response but not 200 - log and try next
                    continue
            except Exception as e:
                continue  # Try next endpoint
        
        # If all endpoints failed, try with user ID in path
        user_id = user_data.get("id")
        if user_id:
            url = f"{API_URL}/users/{user_id}/orders"
            try:
                resp = requests.get(url, headers=headers, params=params, timeout=15)
                if resp.status_code == 200:
                    return resp.json()
            except:
                pass
        
        print(f"  ⚠️  Order listing endpoint not available (all endpoints returned 404)")
        print(f"    The Limitless API may not expose a public order listing endpoint.")
        print(f"    You can still cancel orders if you know the order ID:")
        print(f"      python3 limitless_order_placer.py --cancel <order_id>")
        print(f"    Order IDs are returned when you place orders successfully.")
        return None
    except Exception as e:
        print(f"  ✗ Error listing orders: {e}")
        return None

def cancel_order(order_id: str) -> Optional[Dict[str, Any]]:
    """Cancel an order by order ID"""
    if not session_cookie or not user_data:
        raise Exception("Not authenticated - call authenticate() first")
    
    try:
        headers = {
            "Content-Type": "application/json",
            "Cookie": f"limitless_session={session_cookie}"
        }
        
        user_id = user_data.get("id")
        
        # Try different possible endpoints
        possible_endpoints = [
            (f"{API_URL}/orders/{order_id}", "DELETE"),
            (f"{API_URL}/orders/{order_id}/cancel", "POST"),
            (f"{API_URL}/user/orders/{order_id}", "DELETE"),
            (f"{API_URL}/user/orders/{order_id}/cancel", "POST"),
            (f"{API_URL}/me/orders/{order_id}", "DELETE"),
            (f"{API_URL}/me/orders/{order_id}/cancel", "POST"),
        ]
        
        # Add user-specific endpoints if user_id is available
        if user_id:
            possible_endpoints.extend([
                (f"{API_URL}/users/{user_id}/orders/{order_id}", "DELETE"),
                (f"{API_URL}/users/{user_id}/orders/{order_id}/cancel", "POST"),
            ])
        
        for url, method in possible_endpoints:
            try:
                if method == "DELETE":
                    resp = requests.delete(url, headers=headers, timeout=15)
                else:
                    resp = requests.post(url, headers=headers, timeout=15)
                
                if resp.status_code in [200, 201, 204]:
                    print(f"  ✓ Order {order_id} cancelled successfully")
                    return resp.json() if resp.content else {}
                elif resp.status_code == 404:
                    continue  # Try next endpoint
            except Exception as e:
                continue  # Try next endpoint
        
        print(f"  ✗ Failed to cancel order: All endpoints returned 404 or error")
        print(f"    Tried: {len(possible_endpoints)} different endpoints")
        return None
    except Exception as e:
        print(f"  ✗ Error cancelling order: {e}")
        return None

def cancel_all_orders(market_slug: Optional[str] = None) -> int:
    """Cancel all orders (optionally for a specific market)"""
    if not session_cookie or not user_data:
        raise Exception("Not authenticated - call authenticate() first")
    
    print(f"\n📋 Fetching orders{f' for market: {market_slug}' if market_slug else ''}...")
    orders_data = list_orders(market_slug)
    
    if not orders_data:
        print("   No orders found or failed to fetch orders")
        return 0
    
    # Handle different response formats
    orders = []
    if isinstance(orders_data, list):
        orders = orders_data
    elif isinstance(orders_data, dict):
        orders = orders_data.get("data", orders_data.get("orders", []))
    
    if not orders:
        print("   No orders to cancel")
        return 0
    
    print(f"   Found {len(orders)} order(s)\n")
    
    cancelled = 0
    for order in orders:
        order_id = order.get("id") or order.get("orderId")
        if not order_id:
            continue
        
        # Display order info
        side = order.get("side", "")
        side_name = "YES" if side == 0 or side == "0" or side == "YES" else "NO" if side == 1 or side == "1" or side == "NO" else "?"
        action = "BUY" if order.get("side") == 0 or str(order.get("side")) == "0" else "SELL"
        price = order.get("price", "?")
        quantity = order.get("quantity") or order.get("takerAmount", "?")
        market = order.get("marketSlug", order.get("market", "?"))
        
        print(f"  Cancelling order {order_id}:")
        print(f"    Market: {market}")
        print(f"    Side: {side_name} {action}")
        print(f"    Price: ${price}")
        print(f"    Quantity: {quantity}")
        
        result = cancel_order(str(order_id))
        if result is not None:
            cancelled += 1
        time.sleep(0.2)  # Small delay between cancellations
    
    print(f"\n✅ Cancelled {cancelled} out of {len(orders)} order(s)")
    return cancelled

def check_active_markets_on_startup():
    """
    Check for currently active BTC markets on startup and place orders.
    This handles the case where markets are already open when the script starts.
    """
    print("\n🔍 Checking for currently active BTC markets...")
    try:
        resp = requests.get(f"{API_URL}/markets/active", timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("data", [])
            
            # Filter for BTC hourly "above" markets
            btc_markets = [
                m for m in markets
                if "dollarbtc-above" in m.get("slug", "")
                and "BTC" in (m.get("title") or m.get("name", ""))
                and "above" in (m.get("title") or m.get("name", ""))
                and not m.get("expired", False)
                and m.get("slug") not in seen_market_slugs
            ]
            
            if btc_markets:
                print(f"   Found {len(btc_markets)} active BTC market(s)")
                for market in btc_markets:
                    process_market_orders(market)
            else:
                print("   No new active BTC markets found")
        else:
            print(f"   ⚠ Could not fetch active markets: {resp.status_code}")
    except Exception as e:
        print(f"   ⚠ Error checking active markets: {e}")

def find_current_btc_hourly_market() -> Optional[Dict[str, Any]]:
    """Find the current active hourly BTC market"""
    try:
        resp = requests.get(f"{API_URL}/markets/active", timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("data", [])
            
            # Filter for current BTC hourly "above" markets (not expired)
            btc_markets = [
                m for m in markets
                if "dollarbtc-above" in m.get("slug", "")
                and "BTC" in (m.get("title") or m.get("name", ""))
                and "above" in (m.get("title") or m.get("name", ""))
                and not m.get("expired", False)
            ]
            
            if btc_markets:
                # Sort by expiry (most recent first) and return the first one
                btc_markets.sort(key=lambda m: m.get("expiryISO", ""), reverse=True)
                return btc_markets[0]
    except Exception as e:
        print(f"   ⚠ Error finding current market: {e}")
    return None

def get_market_token_ids(market_slug: str) -> Tuple[Optional[str], Optional[str]]:
    """Get YES and NO token IDs for a Limitless market"""
    try:
        resp = requests.get(f"{API_URL}/markets/{market_slug}", timeout=20)
        if resp.status_code == 200:
            market_data = resp.json()
            tokens = market_data.get("tokens", {})
            yes_token_id = tokens.get("yes") or tokens.get("YES")
            no_token_id = tokens.get("no") or tokens.get("NO")
            return yes_token_id, no_token_id
    except Exception as e:
        print(f"   ⚠ Error fetching market: {e}")
    return None, None

def polymarket_slug_for_current_hour_et(now: Optional[datetime] = None) -> str:
    """Generate Polymarket slug for current hour in ET timezone (matching log-markets.ts)"""
    if now is None:
        now = datetime.now()
    
    # Use US Eastern timezone - match log-markets.ts format exactly
    if PYTZ_AVAILABLE:
        et_tz = pytz.timezone('America/New_York')
        et_time = now.astimezone(et_tz)
    else:
        # Fallback without pytz (less accurate but works)
        from zoneinfo import ZoneInfo
        try:
            et_tz = ZoneInfo('America/New_York')
            et_time = now.astimezone(et_tz)
        except:
            # Final fallback - assume ET (approximate)
            et_time = now
    
    month_map = {1: 'january', 2: 'february', 3: 'march', 4: 'april', 5: 'may', 6: 'june',
                 7: 'july', 8: 'august', 9: 'september', 10: 'october', 11: 'november', 12: 'december'}
    month = month_map.get(et_time.month, 'january')
    day = str(et_time.day)
    
    # Format hour: 12-hour format without leading zero
    hour_12 = et_time.hour % 12
    if hour_12 == 0:
        hour_12 = 12
    hour_str = str(hour_12)
    
    period = 'am' if et_time.hour < 12 else 'pm'
    
    return f"bitcoin-up-or-down-{month}-{day}-{hour_str}{period}-et"

def fetch_gamma_market_by_slug_url(url_or_slug: str) -> Optional[Dict[str, Any]]:
    """Fetch Polymarket market by slug/URL from Gamma API (matching log-markets.ts fetchGammaMarketBySlugUrl)"""
    headers = {"User-Agent": "HourlyMarketArbitrage/0.1"}
    
    # Extract slug from URL if needed
    slug = url_or_slug
    if "/" in url_or_slug:
        # Extract slug from URL (matching TypeScript extractSlug function)
        try:
            from urllib.parse import urlparse
            parsed = urlparse(url_or_slug)
            parts = [p for p in parsed.path.split('/') if p]
            # Find index of 'event', 'market', 'events', or 'markets'
            idx = -1
            for i, part in enumerate(parts):
                if part in ['event', 'market', 'events', 'markets']:
                    idx = i
                    break
            if idx >= 0 and idx + 1 < len(parts):
                slug = parts[idx + 1]
            else:
                # Fallback: last segment
                slug = parts[-1] if parts else url_or_slug
        except:
            slug = url_or_slug.split('/')[-1]
    
    if not slug:
        return None
    
    # Try multiple endpoints (matching TypeScript implementation)
    endpoints = [
        f"https://gamma-api.polymarket.com/markets/slug/{slug}",
        f"https://gamma-api.polymarket.com/events/slug/{slug}",
    ]
    
    for endpoint in endpoints:
        try:
            resp = requests.get(endpoint, timeout=10, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                if not data:
                    continue
                
                # markets/slug may return the market directly
                if data.get("id") or data.get("_id"):
                    return {
                        "id": str(data.get("id") or data.get("_id")),
                        "slug": data.get("slug"),
                        "title": data.get("title"),
                        "question": data.get("question"),
                        "endDate": data.get("endDate"),
                    }
                
                # events/slug may return an event with markets array
                if isinstance(data.get("markets"), list) and len(data["markets"]) > 0:
                    m = data["markets"][0]
                    if m and (m.get("id") or m.get("_id")):
                        return {
                            "id": str(m.get("id") or m.get("_id")),
                            "slug": m.get("slug"),
                            "title": m.get("title"),
                            "question": m.get("question"),
                            "endDate": m.get("endDate"),
                        }
        except:
            # try next endpoint
            continue
    
    return None

def find_current_polymarket_hourly_btc_market() -> Optional[Dict[str, Any]]:
    """Find the current hourly BTC market on Polymarket (matching log-markets.ts approach)"""
    headers = {"User-Agent": "HourlyMarketArbitrage/0.1"}
    now = datetime.now()
    
    # First try discovery (same as log-markets.ts)
    try:
        resp = requests.get(f"{POLYMARKET_HOST}/markets", timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            markets = data if isinstance(data, list) else data.get("markets", [])
            
            btc_markets = []
            for market in markets:
                title = (market.get("title") or market.get("question") or "").lower()
                has_bitcoin = "bitcoin" in title or "btc" in title
                has_up_down = ("up" in title and "down" in title) or "up or down" in title
                has_hour = any(x in title for x in ["am", "pm", ":00", "hour", "1h"])
                
                if has_bitcoin and has_up_down and has_hour:
                    end_date = market.get("endDate") or market.get("closeTime")
                    market_id = market.get("id")
                    if end_date and market_id:
                        try:
                            end_time = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                            if end_time > now:
                                btc_markets.append({
                                    "id": str(market_id),
                                    "title": market.get("title") or market.get("question"),
                                    "endDate": end_date,
                                })
                        except:
                            pass
            
            if btc_markets:
                btc_markets.sort(key=lambda m: m.get("endDate", ""), reverse=True)
                return btc_markets[0]
    except Exception as e:
        pass
    
    # Fallback: Construct slug and fetch (same as log-markets.ts)
    try:
        slug = polymarket_slug_for_current_hour_et()
        url = f"https://polymarket.com/event/{slug}"
        market = fetch_gamma_market_by_slug_url(url)
        if market and market.get("id"):
            return {
                "id": market["id"],
                "title": market.get("title") or market.get("question") or market["id"],
                "endDate": market.get("endDate"),
            }
    except Exception as e:
        pass
    
    # Fallback to CLOB API
    try:
        resp = requests.get(f"{POLYMARKET_HOST}/markets", timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            markets = data if isinstance(data, list) else data.get("markets", [])
            
            btc_markets = []
            for market in markets:
                title = (market.get("title") or market.get("question") or "").lower()
                has_bitcoin = "bitcoin" in title or "btc" in title
                has_up_down = ("up" in title and "down" in title) or "up or down" in title
                has_hour = any(x in title for x in ["am", "pm", ":00"])
                
                if has_bitcoin and has_up_down and has_hour:
                    end_date = market.get("endDate") or market.get("closeTime")
                    if end_date:
                        try:
                            end_time = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                            if end_time > now:
                                btc_markets.append({
                                    "id": market.get("id"),
                                    "title": market.get("title") or market.get("question"),
                                    "endDate": end_date,
                                })
                        except:
                            pass
            
            if btc_markets:
                btc_markets.sort(key=lambda m: m.get("endDate", ""), reverse=True)
                return btc_markets[0]
    except Exception as e:
        print(f"   ⚠ Error finding Polymarket market: {e}")
    return None

def approve_usdc_spending(amount: Optional[int] = None, check_usdc_e: bool = True) -> bool:
    """Approve USDC and USDC.e spending on Polymarket Exchange contract"""
    # Try to import web3 if not already available
    try:
        from web3 import Web3
        try:
            from web3.middleware import geth_poa_middleware
            USE_POA_MIDDLEWARE = True
        except ImportError:
            USE_POA_MIDDLEWARE = False  # Not needed in newer web3 versions or Polygon
    except ImportError:
        print("ERROR: web3 not installed. Install with: pip install web3")
        return False
    
    if not POLYMARKET_PRIVATE_KEY:
        print("ERROR: POLYMARKET_PRIVATE_KEY not set")
        return False
    
    try:
        # Setup Web3 connection to Polygon
        w3 = Web3(Web3.HTTPProvider(POLYGON_RPC_URL))
        
        # Polygon is a Proof-of-Authority chain, so we may need this middleware
        # (Not required in newer web3 versions)
        if USE_POA_MIDDLEWARE:
            try:
                w3.middleware_onion.inject(geth_poa_middleware, layer=0)
            except:
                pass  # Middleware may not be needed
        
        # Setup account
        private_key = POLYMARKET_PRIVATE_KEY
        if not private_key.startswith("0x"):
            private_key = "0x" + private_key
        
        account = Account.from_key(private_key)
        wallet_address = account.address
        
        print(f"   Wallet: {wallet_address}")
        
        # Determine which address to check/approve allowance for
        # For POLY_PROXY (signature_type=1), approve for proxy wallet (where USDC is)
        # For EOA (signature_type=0), approve for MetaMask wallet
        if POLYMARKET_SIGNATURE_TYPE == 1 and POLYMARKET_PROXY_ADDRESS:
            allowance_address = Web3.to_checksum_address(POLYMARKET_PROXY_ADDRESS)
            print(f"   Mode: POLY_PROXY - Checking/approving for proxy: {allowance_address}")
            print(f"   ⚠️  IMPORTANT: This must match your Polymarket PROFILE address (top right), not deposit address!")
        else:
            allowance_address = Web3.to_checksum_address(wallet_address)
            print(f"   Mode: EOA - Checking/approving for wallet: {allowance_address}")
        
        print(f"   USDC Contract: {USDC_CONTRACT_ADDRESS}")
        print(f"   USDC.e Contract: {USDC_E_CONTRACT_ADDRESS}")
        print(f"   Exchange Contract: {POLYMARKET_EXCHANGE_CONTRACT}")
        
        # ABI for checking allowances
        usdc_abi_allowance = [
            {
                "constant": True,
                "inputs": [
                    {"name": "_owner", "type": "address"},
                    {"name": "_spender", "type": "address"}
                ],
                "name": "allowance",
                "outputs": [{"name": "", "type": "uint256"}],
                "type": "function"
            }
        ]
        
        # Check USDC allowance
        usdc_contract_read = w3.eth.contract(address=Web3.to_checksum_address(USDC_CONTRACT_ADDRESS), abi=usdc_abi_allowance)
        current_allowance_usdc = usdc_contract_read.functions.allowance(
            allowance_address,
            Web3.to_checksum_address(POLYMARKET_EXCHANGE_CONTRACT)
        ).call()
        
        # Check USDC.e allowance (if different contract)
        current_allowance_usdc_e = 0
        if USDC_E_CONTRACT_ADDRESS.lower() != USDC_CONTRACT_ADDRESS.lower():
            usdc_e_contract_read = w3.eth.contract(address=Web3.to_checksum_address(USDC_E_CONTRACT_ADDRESS), abi=usdc_abi_allowance)
            current_allowance_usdc_e = usdc_e_contract_read.functions.allowance(
                allowance_address,
                Web3.to_checksum_address(POLYMARKET_EXCHANGE_CONTRACT)
            ).call()
            print(f"   Current USDC Allowance: {current_allowance_usdc / 1e6:.2f} USDC")
            print(f"   Current USDC.e Allowance: {current_allowance_usdc_e / 1e6:.2f} USDC.e")
        else:
            print(f"   Current USDC/USDC.e Allowance: {current_allowance_usdc / 1e6:.2f} (same contract)")
        
        # Check if we have sufficient allowance
        sufficient_usdc = current_allowance_usdc > 1000 * 1e6
        sufficient_usdc_e = True
        if USDC_E_CONTRACT_ADDRESS.lower() != USDC_CONTRACT_ADDRESS.lower():
            sufficient_usdc_e = current_allowance_usdc_e > 1000 * 1e6
        
        # If we have sufficient allowance and amount is None, skip
        if amount is None and sufficient_usdc and sufficient_usdc_e:
            if USDC_E_CONTRACT_ADDRESS.lower() != USDC_CONTRACT_ADDRESS.lower():
                print(f"   ✓ Sufficient allowances set (USDC: {current_allowance_usdc / 1e6:.2f}, USDC.e: {current_allowance_usdc_e / 1e6:.2f})")
            else:
                print(f"   ✓ Sufficient allowance already set ({current_allowance_usdc / 1e6:.2f} USDC/USDC.e)")
            return True
        
        # If USDC.e needs approval and it's different, approve it first
        needs_usdc_e_approval = False
        if check_usdc_e and USDC_E_CONTRACT_ADDRESS.lower() != USDC_CONTRACT_ADDRESS.lower() and not sufficient_usdc_e:
            needs_usdc_e_approval = True
            print(f"   ⚠️  USDC.e allowance insufficient, will approve after USDC")
        
        # Set approval amount (max uint256 if amount not specified)
        if amount is None:
            approval_amount = 2**256 - 1  # Maximum approval
            print(f"   Setting approval: Maximum (unlimited)")
        else:
            approval_amount = int(amount * 1e6)  # USDC has 6 decimals
            print(f"   Setting approval: {amount} USDC")
        
        # USDC ABI for approve function
        usdc_abi = [
            {
                "constant": False,
                "inputs": [
                    {"name": "_spender", "type": "address"},
                    {"name": "_value", "type": "uint256"}
                ],
                "name": "approve",
                "outputs": [{"name": "", "type": "bool"}],
                "type": "function"
            }
        ]
        
        usdc_contract = w3.eth.contract(address=Web3.to_checksum_address(USDC_CONTRACT_ADDRESS), abi=usdc_abi)
        
        # Build transaction
        # Note: Transaction must be sent FROM the approval_address (the address that owns the USDC)
        # If approval_address is proxy, we can't send from it directly - we'd need proxy authorization
        # For now, we'll send from wallet_address and it will approve on behalf of approval_address
        # Actually, we can only approve for the address that signs (wallet_address)
        # So if we need proxy approval, the proxy must authorize the wallet to approve on its behalf
        # OR the wallet must directly control the proxy's USDC
        
        # Approval address is where USDC is held (proxy for POLY_PROXY, wallet for EOA)
        approval_address = allowance_address
        # But transaction must be sent from the wallet that can sign (wallet_address)
        # Note: For proxy, we can only approve if the wallet controls the proxy
        # If proxy is Gnosis Safe, this won't work - user must approve via Polymarket UI
        nonce = w3.eth.get_transaction_count(Web3.to_checksum_address(wallet_address))
        
        # Get gas price
        gas_price = w3.eth.gas_price
        print(f"   Gas Price: {gas_price / 1e9:.2f} Gwei")
        
        # Build transaction for USDC approval
        # For proxy wallets, we can only approve if wallet controls it
        # Otherwise, user needs to approve via Polymarket UI
        txn = usdc_contract.functions.approve(
            Web3.to_checksum_address(POLYMARKET_EXCHANGE_CONTRACT),
            approval_amount
        ).build_transaction({
            'from': approval_address,  # The address that holds USDC
            'nonce': nonce,
            'gas': 100000,
            'gasPrice': gas_price,
            'chainId': POLYMARKET_CHAIN_ID
        })
        
        # Sign and send transaction
        print(f"   Signing transaction...")
        signed_txn = w3.eth.account.sign_transaction(txn, private_key)
        
        print(f"   Sending transaction...")
        # Use raw_transaction (newer web3) or rawTransaction (older web3)
        raw_tx = getattr(signed_txn, 'raw_transaction', None) or getattr(signed_txn, 'rawTransaction', None)
        if not raw_tx:
            raise Exception("Could not get raw transaction from signed transaction")
        txn_hash = w3.eth.send_raw_transaction(raw_tx)
        print(f"   Transaction Hash: {txn_hash.hex()}")
        print(f"   Waiting for confirmation...")
        
        # Wait for transaction receipt
        receipt = w3.eth.wait_for_transaction_receipt(txn_hash, timeout=120)
        
        if receipt.status == 1:
            print(f"   ✓✓✓ USDC Spending Approved Successfully! ✓✓✓")
            print(f"   Block: {receipt.blockNumber}")
            print(f"   Gas Used: {receipt.gasUsed}")
            return True
        else:
            print(f"   ✗ Transaction failed")
            return False
            
    except Exception as e:
        print(f"   ✗ Error approving USDC: {e}")
        import traceback
        traceback.print_exc()
        return False

def get_polymarket_token_ids(market_id: str, maybe_slug: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Get YES (up) and NO (down) token IDs for a Polymarket market"""
    headers = {"User-Agent": "HourlyMarketArbitrage/0.1"}
    
    # Try by numeric market ID first
    try:
        resp = requests.get(f"https://gamma-api.polymarket.com/markets/{market_id}", timeout=10, headers=headers)
        if resp.status_code == 200:
            data = resp.json()
            token_ids = data.get("clobTokenIds", [])
            if isinstance(token_ids, str):
                try:
                    token_ids = json.loads(token_ids)
                except:
                    pass
            if isinstance(token_ids, list) and len(token_ids) >= 2:
                # First token is typically YES (up), second is NO (down)
                return token_ids[0], token_ids[1]
    except Exception as e:
        pass
    
    # Try by slug if provided
    if maybe_slug:
        try:
            resp = requests.get(f"https://gamma-api.polymarket.com/markets/slug/{maybe_slug}", timeout=10, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                token_ids = data.get("clobTokenIds", [])
                if isinstance(token_ids, str):
                    try:
                        token_ids = json.loads(token_ids)
                    except:
                        pass
                if isinstance(token_ids, list) and len(token_ids) >= 2:
                    return token_ids[0], token_ids[1]
        except Exception as e:
            pass
    
    return None, None

def init_polymarket_client() -> Optional[Any]:
    """Initialize and return Polymarket client"""
    global polymarket_client
    
    if not POLYMARKET_AVAILABLE:
        raise Exception("py-clob-client not installed. Install with: pip install py-clob-client")
    
    # Use signer private key if available (for POLY_PROXY), otherwise fall back to regular key
    signing_key = POLYMARKET_SIGNER_PRIVATE_KEY or POLYMARKET_PRIVATE_KEY
    
    if not signing_key:
        raise Exception("POLYMARKET_SIGNER_PRIVATE_KEY or POLYMARKET_PRIVATE_KEY or PRIVATE_KEY environment variable not set")
    
    if polymarket_client is None:
        try:
            # Ensure private key has 0x prefix if needed
            private_key = signing_key
            if private_key and not private_key.startswith("0x"):
                private_key = "0x" + private_key
            
            # Verify which key we're using
            from eth_account import Account
            account = Account.from_key(private_key)
            signer_address = account.address
            print(f"   Using signer address: {signer_address}")
            if POLYMARKET_SIGNER_PRIVATE_KEY:
                print(f"   ✓ Using POLYMARKET_SIGNER_PRIVATE_KEY (signer address for POLY_PROXY)")
            else:
                print(f"   ⚠️  Using POLYMARKET_PRIVATE_KEY (fallback - may not match expected signer)")
            
            # Build client args
            # For EOA (signature_type=0), don't use funder
            # For POLY_PROXY (signature_type=1), funder is required
            client_kwargs = {
                "host": POLYMARKET_HOST,
                "key": private_key,
                "chain_id": POLYMARKET_CHAIN_ID,
                "signature_type": POLYMARKET_SIGNATURE_TYPE,
            }
            if POLYMARKET_SIGNATURE_TYPE == 1 and POLYMARKET_PROXY_ADDRESS:
                client_kwargs["funder"] = POLYMARKET_PROXY_ADDRESS
                print(f"   ⚠️  IMPORTANT: Using funder={POLYMARKET_PROXY_ADDRESS}")
                print(f"   This MUST match your Polymarket PROFILE address (top right corner)")
                print(f"   NOT the deposit address or MetaMask EOA address!")
            
            polymarket_client = ClobClient(**client_kwargs)
            # Set API credentials - this creates/derives them if needed
            api_creds = polymarket_client.create_or_derive_api_creds()
            polymarket_client.set_api_creds(api_creds)
            print(f"✓ Polymarket client initialized")
            return polymarket_client
        except Exception as e:
            raise Exception(f"Failed to initialize Polymarket client: {e}")
    
    return polymarket_client

def place_polymarket_order(
    market_id: str,
    token_id: str,
    side: str,  # "YES" or "NO"
    price: float,
    quantity: float,
    is_buy: bool,
    order_type: str = "GTC",  # "GTC" for limit order, "FOK" for market order
    return_details: bool = False,
) -> Optional[Tuple[bool, Dict[str, Any]]]:
    """Place a limit or market order on Polymarket"""
    try:
        client = init_polymarket_client()
        
        if order_type == "FOK":
            # Market order - use direct amount/shares, not price*quantity calculation
            if is_buy:
                # FOK market buy: use USDC spend amount directly
                usdc_amount = price  # price parameter now represents USDC amount for FOK buy
                market_order_args = MarketOrderArgs(
                    token_id=token_id,
                    amount=usdc_amount,  # Direct USDC amount
                    side=BUY,
                    order_type=OrderType.FOK
                )
                signed_order = client.create_market_order(market_order_args)
                resp = client.post_order(signed_order, OrderType.FOK)
            else:
                # FOK market sell: use share quantity directly
                share_quantity = quantity  # quantity parameter represents shares for FOK sell
                market_order_args = MarketOrderArgs(
                    token_id=token_id,
                    amount=share_quantity,  # Direct share quantity
                    side=SELL,
                    order_type=OrderType.FOK
                )
                signed_order = client.create_market_order(market_order_args)
                resp = client.post_order(signed_order, OrderType.FOK)
        else:
            # Limit order (GTC) - use price and quantity as before
            order_args = OrderArgs(
                price=price,
                size=quantity,
                side=BUY if is_buy else SELL,
                token_id=token_id
            )
            signed_order = client.create_order(order_args)
            resp = client.post_order(signed_order, OrderType.GTC)
        
        action = "BUY" if is_buy else "SELL"
        
        if order_type == "FOK":
            if is_buy:
                print(f"  ✓ {side} {action} market order placed: ${price:.2f} USDC value @ market price")
            else:
                print(f"  ✓ {side} {action} market order placed: {quantity} shares @ market price")
        else:
            total_value = price * quantity
            print(f"  ✓ {side} {action} limit order placed: {quantity} shares @ ${price:.4f} (${total_value:.2f} total)")
        
        if "orderID" in resp:
            print(f"    Order ID: {resp.get('orderID')}")
        elif "id" in resp:
            print(f"    Order ID: {resp.get('id')}")
        
        if return_details:
            return True, resp
        return resp
    except Exception as e:
        error_msg = str(e)
        # Print more detailed error information
        if hasattr(e, 'status_code'):
            print(f"  ✗ Error placing {side} order on Polymarket: Status {e.status_code}")
        if hasattr(e, 'error_message'):
            print(f"    Error details: {e.error_message}")
        print(f"  ✗ Full error: {error_msg}")

        # Provide troubleshooting tips
        print(f"\n  💡 Troubleshooting tips:")
        print(f"     - Verify POLYMARKET_SIGNATURE_TYPE matches your wallet (1=Magic/Email, 2=Browser)")
        print(f"     - Check POLYMARKET_PROXY_ADDRESS matches your Polymarket deposit address")
        print(f"     - Ensure you have USDC balance and have traded at least once on Polymarket")

        if return_details:
            payload: Dict[str, Any] = {"error": error_msg}
            if hasattr(e, 'status_code'):
                payload["status"] = getattr(e, 'status_code')
            if hasattr(e, 'error_message'):
                payload["details"] = getattr(e, 'error_message')
            return False, payload

        return None

def process_market_orders(market: Dict[str, Any]):
    """Process a market and place orders for YES and NO"""
    market_slug = market.get("slug", "")
    if not market_slug or market_slug in seen_market_slugs:
        return
    
    market_title = market.get("title") or market.get("name", "")
    print(f"\n📊 Processing market: {market_title}")
    print(f"   Slug: {market_slug}")
    
    # Get token IDs
    tokens = market.get("tokens", {})
    yes_token_id = tokens.get("yes") or tokens.get("YES")
    no_token_id = tokens.get("no") or tokens.get("NO")
    
    if not yes_token_id or not no_token_id:
        # Fetch market details if tokens not available
        print("   Fetching market details...")
        yes_token_id, no_token_id = get_market_token_ids(market_slug)
    
    if yes_token_id and no_token_id:
        print(f"   Token IDs - YES: {yes_token_id}, NO: {no_token_id}\n")
        
        # Place orders using default price and quantity
        yes_result = place_order(market_slug, yes_token_id, "YES", PRICE, AMOUNT, is_buy=True)
        time.sleep(0.3)  # Small delay between orders
        no_result = place_order(market_slug, no_token_id, "NO", PRICE, AMOUNT, is_buy=True)
        
        if yes_result and no_result:
            print(f"\n   ✅ Both orders placed successfully!")
        elif yes_result or no_result:
            print(f"\n   ⚠ Partial success - check order status")
        else:
            print(f"\n   ❌ Failed to place orders")
        
        seen_market_slugs.add(market_slug)
        
        # Save seen markets
        try:
            with open("seen_markets.json", "w") as f:
                json.dump(list(seen_market_slugs), f)
        except:
            pass
    else:
        print(f"   ⚠ Could not find token IDs")

def wait_for_new_btc_hourly_market():
    """Wait for new BTC hourly market using WebSocket"""
    sio = socketio.Client(logger=False, engineio_logger=False)
    
    @sio.event
    def connect():
        print("✓ Connected to Limitless WebSocket")
        print("  Waiting for new BTC hourly market...\n")
    
    @sio.event
    def disconnect():
        print("\n✗ Disconnected from WebSocket")
    
    @sio.on("market_added")  # NOTE: Verify event name with Limitless API docs
    def on_market_added(data):
        """Handle new market event from WebSocket"""
        try:
            market = data.get("market", {}) or data
            market_slug = market.get("slug", "")
            market_title = market.get("title") or market.get("name", "")
            
            # Filter for BTC hourly "above" markets
            if (market_slug and 
                "dollarbtc-above" in market_slug and
                "BTC" in market_title and
                "above" in market_title and
                market_slug not in seen_market_slugs):
                
                print(f"\n🆕 New BTC market detected!")
                print(f"   Title: {market_title}")
                print(f"   Slug: {market_slug}")
                
                # Extract token IDs (may be in market object or need to fetch)
                tokens = market.get("tokens", {})
                yes_token_id = tokens.get("yes") or tokens.get("YES")
                no_token_id = tokens.get("no") or tokens.get("NO")
                
                if not yes_token_id or not no_token_id:
                    # Fetch market details if tokens not in event
                    print("   Fetching market details...")
                    try:
                        resp = requests.get(f"{API_URL}/markets/{market_slug}", timeout=10)
                        if resp.status_code == 200:
                            market_data = resp.json()
                            tokens = market_data.get("tokens", {})
                            yes_token_id = tokens.get("yes") or tokens.get("YES")
                            no_token_id = tokens.get("no") or tokens.get("NO")
                    except Exception as e:
                        print(f"   ⚠ Error fetching market: {e}")
                
                # Create market dict for processing
                market_dict = {
                    "slug": market_slug,
                    "title": market_title,
                    "name": market_title,
                    "tokens": {"yes": yes_token_id, "no": no_token_id} if yes_token_id and no_token_id else {}
                }
                process_market_orders(market_dict)
        except Exception as e:
            print(f"   ✗ Error processing market: {e}")
    
    try:
        # Connect to WebSocket
        sio.connect("wss://api.limitless.exchange/markets", wait_timeout=10)
        print("  Waiting for market events...")
        sio.wait()  # Keep connection alive
    except KeyboardInterrupt:
        print("\n\n👋 Shutting down...")
        sio.disconnect()
    except Exception as e:
        print(f"\n\n✗ WebSocket error: {e}")
        raise

def extract_strike_from_title(title: str, exchange: str) -> Optional[float]:
    """Extract strike price from market title"""
    import re
    
    if not title:
        return None
    
    title_lower = title.lower()
    
    if exchange == "limitless":
        # Limitless format: "$BTC above $109979.22 on Oct 31; 10:00 UTC?"
        match = re.search(r"above \$?(\d+[\d,]*(?:\.\d+)?)", title, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1).replace(",", ""))
            except:
                pass
    
    # Polymarket format: May have "$BTC ... $67000" or "... Up or Down from 67400 ..."
    # Try to find number with $ prefix first
    match = re.search(r"\$(\d+[\d,]*(?:\.\d+)?)", title)
    if match:
        try:
            return float(match.group(1).replace(",", ""))
        except:
            pass
    
    # Try last number in string
    matches = list(re.finditer(r"(\d+[\d,]*(?:\.\d+)?)", title))
    if matches:
        try:
            return float(matches[-1].group(1).replace(",", ""))
        except:
            pass
    
    return None

def discover_all_markets_with_strikes() -> Tuple[List[Dict], List[Dict]]:
    """Discover all BTC hourly markets from both exchanges with strike prices"""
    polymarket_markets = []
    limitless_markets = []
    
    print("🔍 Discovering markets from Polymarket...")
    try:
        resp = requests.get(f"{POLYMARKET_HOST}/markets", timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            markets = data if isinstance(data, list) else data.get("markets", [])
            
            for market in markets:
                title = (market.get("title") or market.get("question") or "").lower()
                has_bitcoin = "bitcoin" in title or "btc" in title
                has_up_down = ("up" in title and "down" in title) or "up or down" in title
                has_hour = any(x in title for x in ["am", "pm", ":00", "hour", "1h"])
                
                if has_bitcoin and has_up_down and has_hour:
                    end_date = market.get("endDate") or market.get("closeTime")
                    market_id = market.get("id")
                    if end_date and market_id:
                        try:
                            end_time = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                            if end_time > datetime.now():
                                strike = extract_strike_from_title(
                                    market.get("title") or market.get("question") or "",
                                    "polymarket"
                                )
                                polymarket_markets.append({
                                    "exchange": "polymarket",
                                    "id": str(market_id),
                                    "title": market.get("title") or market.get("question"),
                                    "strike": strike,
                                    "endDate": end_date,
                                })
                        except:
                            pass
        print(f"   Found {len(polymarket_markets)} Polymarket markets")
    except Exception as e:
        print(f"   ⚠ Error discovering Polymarket markets: {e}")
    
    print("🔍 Discovering markets from Limitless...")
    try:
        resp = requests.get(f"{API_URL}/markets/active", timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("data", [])
            
            for market in markets:
                slug = market.get("slug", "")
                title = (market.get("title") or market.get("name") or "").lower()
                
                if ("dollarbtc-above" in slug and 
                    "btc" in title and 
                    "above" in title and 
                    not market.get("expired", False)):
                    strike = extract_strike_from_title(
                        market.get("title") or market.get("name") or "",
                        "limitless"
                    )
                    limitless_markets.append({
                        "exchange": "limitless",
                        "slug": slug,
                        "title": market.get("title") or market.get("name"),
                        "strike": strike,
                        "endDate": market.get("expirationDate"),
                    })
        print(f"   Found {len(limitless_markets)} Limitless markets")
    except Exception as e:
        print(f"   ⚠ Error discovering Limitless markets: {e}")
    
    return polymarket_markets, limitless_markets

# ============================================================================
# Helper functions for sureprofit monitoring (using same logic as hourly_btc_market_logger.py)
# ============================================================================

# Cache BTC start-of-hour prices to avoid repeated external calls
btc_start_price_cache_sureprofit = {}

def fetch_btc_usd_price_at_sureprofit(timestamp_ms: int) -> Optional[float]:
    """Fetch BTC/USD price from Binance API at a specific timestamp."""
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

def get_polymarket_effective_strike_sureprofit(expiry_iso: str) -> Optional[float]:
    """Get Polymarket effective strike by fetching BTC price at hour start."""
    expiry_dt = datetime.fromisoformat(expiry_iso.replace('Z', '+00:00'))
    hour_start_ms = int((expiry_dt.timestamp() - 3600) * 1000)
    key = str(hour_start_ms)
    
    if key in btc_start_price_cache_sureprofit:
        return btc_start_price_cache_sureprofit[key]
    
    price = fetch_btc_usd_price_at_sureprofit(hour_start_ms)
    if price is not None:
        btc_start_price_cache_sureprofit[key] = price
    
    return price

def parse_maybe_array(input_data):
    """Parse input that might be an array or JSON string."""
    if isinstance(input_data, list):
        return input_data
    if isinstance(input_data, str):
        try:
            arr = json.loads(input_data)
            return arr if isinstance(arr, list) else None
        except:
            return None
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
    except:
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
    except:
        return {'bid': None, 'ask': None}

def fetch_polymarket_top_of_book_sureprofit(market):
    """Fetch top of book for a Polymarket market (for sureprofit feature)."""
    # Use existing get_polymarket_token_ids function
    market_id = market.get('marketId') or market.get('id')
    if not market_id:
        return market
    
    yes_token_id, no_token_id = get_polymarket_token_ids(market_id)
    if not yes_token_id or not no_token_id:
        return market
    
    up_book = fetch_book_by_token_id(yes_token_id)
    down_book = fetch_book_by_token_id(no_token_id)
    
    return {
        **market,
        'yes': {'bestBid': up_book['bid'], 'bestAsk': up_book['ask']},
        'no': {'bestBid': down_book['bid'], 'bestAsk': down_book['ask']}
    }

def fetch_limitless_orderbook_best_sureprofit(slug: str):
    """Fetch Limitless orderbook best bid/ask (for sureprofit feature)."""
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
    except:
        return None

def is_bitcoin_up_down_hourly(title_or_question: str) -> bool:
    """Check if title matches Bitcoin Up/Down hourly pattern."""
    t = title_or_question.lower()
    has_bitcoin = 'bitcoin' in t or 'btc' in t
    has_up_down = 'up or down' in t or ('up' in t and 'down' in t)
    has_hour = bool(re.search(r'\b[0-1]?[0-9](am|pm)\b', t, re.I)) or ':00' in t
    return has_bitcoin and has_up_down and has_hour

def discover_polymarket_hourly_btc_sureprofit():
    """Discover Polymarket hourly BTC markets (using same logic as logger)."""
    # Try CLOB API first
    url = "https://clob.polymarket.com/markets"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        items = data if isinstance(data, list) else data.get('markets', [])
        filtered = [
            item for item in items
            if is_bitcoin_up_down_hourly(item.get('title', '') or item.get('question', ''))
        ]
        
        polys = [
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
        polys = []
    
    # Add Polymarket current hour market if discovery found nothing (same as logger)
    poly_raw = list(polys)
    if not polys:
        poly_slug = polymarket_slug_for_current_hour_et()
        poly_url = f"https://polymarket.com/event/{poly_slug}"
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
    
    return poly_raw

def discover_limitless_current_hour_btc_sureprofit():
    """Discover active Limitless BTC markets (using same logic as logger)."""
    try:
        url = "https://api.limitless.exchange/markets/active"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        markets = data.get('data', [])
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
        return []

def calculate_sure_profit(pm_data: Dict, lm_data: Dict) -> Optional[float]:
    """Calculate sure_profit from market data (same logic as hourly_btc_market_logger.py)."""
    pm_yes_ask = pm_data.get('yes_ask')
    pm_no_ask = pm_data.get('no_ask')
    lm_yes_ask = lm_data.get('yes_ask')
    lm_no_ask = lm_data.get('no_ask')
    
    pm_strike = pm_data.get('strike')
    lm_strike = lm_data.get('strike')
    
    if None in [pm_yes_ask, pm_no_ask, lm_yes_ask, lm_no_ask, pm_strike, lm_strike]:
        return None
    
    pm_is_lower = pm_strike <= lm_strike
    
    if pm_is_lower:
        sure_profit = (1 - (pm_yes_ask + lm_no_ask)) * 100
    else:
        sure_profit = (1 - (lm_yes_ask + pm_no_ask)) * 100
    
    return sure_profit

def fetch_current_markets_and_prices_sureprofit() -> Optional[Tuple[Dict, Dict, float]]:
    """Fetch current markets and prices, return matched pair with sure_profit (using same logic as logger)."""
    import concurrent.futures
    
    # Discover markets concurrently (same as logger)
    with concurrent.futures.ThreadPoolExecutor() as executor:
        poly_future = executor.submit(discover_polymarket_hourly_btc_sureprofit)
        limit_future = executor.submit(discover_limitless_current_hour_btc_sureprofit)
        
        try:
            polys = poly_future.result()
        except Exception as e:
            polys = []
        
        try:
            limits = limit_future.result()
        except Exception as e:
            limits = []
    
    if not polys or not limits:
        return None
    
    # Build enriched markets (fetch book/prices) for Polymarket (same as logger)
    poly_markets = []
    for m in polys:
        try:
            m_full = fetch_polymarket_top_of_book_sureprofit(m)
            # Use effective strike (BTC price at hour start) first, fallback to title parsing
            derived_strike = get_polymarket_effective_strike_sureprofit(m_full.get('expiryISO', datetime.now(timezone.utc).isoformat()))
            strike = derived_strike if derived_strike is not None else extract_strike_from_title(m_full['title'], "polymarket")
            m_full['strike'] = strike
            m_full['expiryISO'] = m.get('expiryISO') or m.get('endDate') or datetime.now(timezone.utc).isoformat()
            poly_markets.append(m_full)
        except Exception as e:
            continue
    
    # Process Limitless markets (same date parsing logic as logger)
    limit_markets = []
    for lm in limits:
        try:
            end_date_iso = None
            
            # Try to parse date/time from slug (same as logger)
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
                        except:
                            end_date_iso = end_date
            
            limit_markets.append({
                **lm,
                'strike': extract_strike_from_title(lm.get('title', ''), "limitless"),
                'endDateISO': end_date_iso or datetime.now(timezone.utc).isoformat()
            })
        except:
            continue
    
    # Match markets by expiry (within 2 hours)
    for pm in poly_markets:
        if not (pm.get('expiryISO') and pm.get('strike') is not None):
            continue
        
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
            except:
                continue
        
        if not best_lim or best_lim.get('strike') is None or not best_lim.get('endDateISO'):
            continue
        
        # Fetch Limitless prices
        lm_orderbook = fetch_limitless_orderbook_best_sureprofit(best_lim['slug'])
        if not lm_orderbook:
            continue
        
        # Extract prices
        pm_yes = pm.get('yes', {})
        pm_no = pm.get('no', {})
        pm_yes_bid = pm_yes.get('bestBid', {}).get('price') if pm_yes.get('bestBid') else None
        pm_yes_ask = pm_yes.get('bestAsk', {}).get('price') if pm_yes.get('bestAsk') else None
        pm_no_bid = pm_no.get('bestBid', {}).get('price') if pm_no.get('bestBid') else None
        pm_no_ask = pm_no.get('bestAsk', {}).get('price') if pm_no.get('bestAsk') else None
        
        lm_yes_bid = lm_orderbook.get('yesBid')
        lm_yes_ask = lm_orderbook.get('yesAsk')
        lm_no_bid = lm_orderbook.get('noBid')
        lm_no_ask = lm_orderbook.get('noAsk')
        
        # Check if we have all required prices (same as logger - needs bids and asks)
        if (pm_yes_ask is None or pm_no_ask is None or lm_yes_ask is None or lm_no_ask is None or
            pm_yes_bid is None or pm_no_bid is None):
            continue
        
        # Prepare data structures
        pm_data = {
            'marketId': pm['marketId'],
            'strike': pm['strike'],
            'yes_ask': pm_yes_ask,
            'no_ask': pm_no_ask,
            'yes_bid': pm_yes_bid,
            'no_bid': pm_no_bid,
        }
        
        lm_data = {
            'slug': best_lim['slug'],
            'strike': best_lim['strike'],
            'yes_ask': lm_yes_ask,
            'no_ask': lm_no_ask,
            'yes_bid': lm_yes_bid,
            'no_bid': lm_no_bid,
        }
        
        sure_profit = calculate_sure_profit(pm_data, lm_data)
        if sure_profit is not None:
            return (pm_data, lm_data, sure_profit)
    
    return None

def trigger_sureprofit_orders(pm_data: Dict, lm_data: Dict, buy_amount: float, polymarket_ready: bool = False):
    """Submit a single order on each venue simultaneously and return detailed results."""

    results: List[Dict[str, Any]] = []
    results_lock = threading.Lock()
    global polymarket_client

    def append_result(side_label: str, market: Dict[str, Any], price: float, quantity: float, success: bool, details: Optional[Dict[str, Any]] = None, note: Optional[str] = None):
        entry: Dict[str, Any] = {
            "side": side_label,
            "exchange": market.get("exchange", "unknown"),
            "market": market.get("marketId") or market.get("slug"),
            "strike": market.get("strike"),
            "price": price,
            "quantity": quantity,
            "value": price * quantity,
            "success": success,
        }
        if details:
            entry["details"] = details
        if note:
            entry["note"] = note
        with results_lock:
            results.append(entry)

    def parse_response(resp: Any) -> Tuple[bool, Dict[str, Any]]:
        if isinstance(resp, tuple) and len(resp) == 2 and isinstance(resp[0], bool):
            success, details = resp
        else:
            success = bool(resp)
            details = resp if isinstance(resp, dict) else {}
        return success, details

    def ensure_polymarket_client() -> Tuple[bool, Optional[str]]:
        if not POLYMARKET_AVAILABLE:
            return False, "py-clob-client not installed"
        if not polymarket_client:
            try:
                init_polymarket_client()
            except Exception as e:
                return False, str(e)
        return True, None

    # Determine which market has lower strike
    pm_strike = pm_data.get('strike')
    lm_strike = lm_data.get('strike')

    if pm_strike is None or lm_strike is None:
        print("   ❌ Could not determine strike prices")
        return False, []

    pm_is_lower = pm_strike <= lm_strike

    # YES on lower strike, NO on higher strike
    if pm_is_lower:
        yes_market = {'exchange': 'polymarket', 'marketId': pm_data['marketId'], 'strike': pm_strike}
        no_market = {'exchange': 'limitless', 'slug': lm_data['slug'], 'strike': lm_strike}
        yes_price = pm_data.get('yes_ask', 0.5)
        no_price = lm_data.get('no_ask', 0.5)
    else:
        yes_market = {'exchange': 'limitless', 'slug': lm_data['slug'], 'strike': lm_strike}
        no_market = {'exchange': 'polymarket', 'marketId': pm_data['marketId'], 'strike': pm_strike}
        yes_price = lm_data.get('yes_ask', 0.5)
        no_price = pm_data.get('no_ask', 0.5)

    pm_yes_token_id: Optional[str] = None
    pm_no_token_id: Optional[str] = None
    if yes_market['exchange'] == 'polymarket' or no_market['exchange'] == 'polymarket':
        if ensure_polymarket_client():
            pm_yes_token_id, pm_no_token_id = get_polymarket_token_ids(pm_data['marketId'])

    def build_quantity(price: float) -> float:
        return buy_amount / price if price and price > 0 else buy_amount / 0.5

    plans: List[Dict[str, Any]] = []
    yes_quantity = build_quantity(yes_price) if yes_market['exchange'] == 'polymarket' else 1
    plans.append({
        "label": "YES",
        "market": yes_market,
        "price": yes_price,
        "side": "YES",
        "quantity": yes_quantity,
        "token_id": pm_yes_token_id if yes_market['exchange'] == 'polymarket' else None,
    })

    no_quantity = build_quantity(no_price) if no_market['exchange'] == 'polymarket' else 1
    plans.append({
        "label": "NO",
        "market": no_market,
        "price": no_price,
        "side": "NO",
        "quantity": no_quantity,
        "token_id": pm_no_token_id if no_market['exchange'] == 'polymarket' else None,
    })

    if plans[0]['market']['exchange'] == plans[1]['market']['exchange']:
        note = f"Both legs resolved to {plans[0]['market']['exchange']} - aborting trigger"
        append_result(plans[0]['label'], plans[0]['market'], plans[0]['price'], plans[0]['quantity'], False, note=note)
        append_result(plans[1]['label'], plans[1]['market'], plans[1]['price'], plans[1]['quantity'], False, note=note)
        return False, results

    for plan in plans:
        market = plan['market']
        exchange = market['exchange']
        price = plan['price'] or 0.5
        quantity = plan['quantity']
        side = plan['side']

        if exchange == 'polymarket':
            ok, error = ensure_polymarket_client()
            if not ok:
                append_result(side, market, price, quantity, False, note=error or "Polymarket client unavailable")
                return False, results
            token_id = plan.get('token_id')
            if not token_id:
                append_result(side, market, price, quantity, False, note="Missing Polymarket token ID")
                return False, results
        else:
            yes_id, no_id = get_market_token_ids(market['slug'])
            token_id = yes_id if side == 'YES' else no_id
            if not token_id:
                append_result(side, market, price, quantity, False, note="Missing Limitless token ID")
                return False, results
            plan['token_id'] = token_id

    def execute_plan(plan: Dict[str, Any]):
        market = plan['market']
        exchange = market['exchange']
        price = plan['price'] or 0.5
        quantity = plan['quantity']
        side = plan['side']

        if exchange == 'polymarket':
            token_id = plan.get('token_id')
            if not token_id:
                append_result(side, market, price, quantity, False, note="Missing Polymarket token ID")
                return
            resp = place_polymarket_order(
                market_id=market['marketId'],
                token_id=token_id,
                side=side,
                price=price,
                quantity=quantity,
                is_buy=True,
                order_type="FOK",
                return_details=True,
            )
            success, details = parse_response(resp)
            append_result(side, market, price, quantity, success, details)
            return

        # Limitless order
        token_id = plan.get('token_id')
        if not token_id:
            append_result(side, market, price, quantity, False, note="Missing Limitless token ID")
            return

        resp = place_order(
            market_slug=market['slug'],
            token_id=token_id,
            side=side,
            price=price,
            quantity=int(quantity),
            is_buy=True,
            order_type="FOK",
            return_details=True,
        )
        success, details = parse_response(resp)
        append_result(side, market, price, quantity, success, details)

    threads: List[threading.Thread] = []
    for plan in plans:
        t = threading.Thread(target=execute_plan, args=(plan,), daemon=True)
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    all_success = results and all(r["success"] for r in results)
    return all_success, results

def monitor_sureprofit(target_sure_profit: float, buy_amount: float, poll_interval: float = 0.1):
    """Monitor sure_profit and place orders when threshold is reached."""
    print("\n" + "="*60)
    print("📊 SUREPROFIT MONITORING")
    print("="*60)
    print(f"🎯 Target Sure Profit: {target_sure_profit:.1f}%")
    print(f"💰 Buy Amount per Order: ${buy_amount:.2f}")
    print(f"⏱️  Poll Interval: {poll_interval:.2f}s")
    print("="*60 + "\n")
    
    # Pre-authenticate Limitless
    global session_cookie, user_data
    if not session_cookie or not user_data:
        print("🔐 Authenticating with Limitless...")
        try:
            session_cookie, user_data = authenticate()
            print("   ✓ Limitless authenticated\n")
        except Exception as e:
            print(f"   ✗ Limitless authentication failed: {e}\n")
            return
    
    # Pre-authenticate Polymarket (non-blocking - continue even if it fails)
    polymarket_ready = False
    if POLYMARKET_AVAILABLE:
        print("🔐 Initializing Polymarket client...")
        try:
            init_polymarket_client()
            print("   ✓ Polymarket client initialized\n")
            polymarket_ready = True
        except Exception as e:
            print(f"   ⚠️  Polymarket initialization failed: {e}")
            print("   ⚠️  Polymarket orders will be skipped. Monitoring will continue for Limitless-only trades.\n")
    else:
        print("   ⚠️  Polymarket client not available (py-clob-client not installed)\n")
    
    print("🔍 Pre-discovering markets...")
    market_data = fetch_current_markets_and_prices_sureprofit()
    if not market_data:
        print("   ✗ No matching markets found. Waiting for markets to become available...\n")
    else:
        pm_data, lm_data, current_profit = market_data
        print(f"   ✓ Found matching markets")
        print(f"     Polymarket: Strike ${pm_data['strike']:.2f}, Market ID: {pm_data['marketId']}")
        print(f"     Limitless: Strike ${lm_data['strike']:.2f}, Slug: {lm_data['slug']}")
        print(f"     Current Sure Profit: {current_profit:.1f}%\n")
    
    print("🚀 Starting monitoring loop...\n")
    last_log_time = 0
    log_interval = 5.0  # Log status every 5 seconds
    
    try:
        while True:
            market_data = fetch_current_markets_and_prices_sureprofit()
            
            if market_data:
                pm_data, lm_data, sure_profit = market_data
                current_time = time.time()
                
                # Log status periodically
                if current_time - last_log_time >= log_interval:
                    print(f"[{current_timestamp()}] 📊 Current Sure Profit: {sure_profit:.1f}% (Target: {target_sure_profit:.1f}%)")
                    print(f"   PM Strike: ${pm_data['strike']:.2f}, LM Strike: ${lm_data['strike']:.2f}")
                    last_log_time = current_time
                
                # Check threshold
                if sure_profit >= target_sure_profit:
                    print(f"\n[{current_timestamp()}] 🎯 THRESHOLD HIT! Sure Profit: {sure_profit:.1f}% >= {target_sure_profit:.1f}%")
                    print(f"[{current_timestamp()}] ⚡ Triggering orders...\n")
                    
                    success, order_results = trigger_sureprofit_orders(pm_data, lm_data, buy_amount, polymarket_ready)

                    for res in order_results:
                        status_icon = "✅" if res.get("success") else "⚠️"
                        exchange = res.get("exchange", "?").upper()
                        market_ref = res.get("market")
                        print(f"   {status_icon} {res.get('side')} @ {exchange} | market={market_ref} | strike={res.get('strike')} | price=${res.get('price'):.4f} | qty={res.get('quantity'):.4f} | value=${res.get('value'):.2f}")
                        if res.get("note"):
                            print(f"      Note: {res['note']}")
                        if res.get("details"):
                            print(f"      Details: {res['details']}")

                    if success:
                        print(f"\n✅✅✅ Orders placed successfully!")
                        print(f"   Sure Profit at entry: {sure_profit:.1f}%")
                    else:
                        print(f"\n⚠️  Orders did not complete successfully.\n")
                    print("   Stopping monitoring after first attempt.\n")
                    break
            else:
                # No markets found, wait a bit longer
                time.sleep(poll_interval * 5)
            
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        print("\n\n👋 Monitoring stopped by user")

def place_spread_orders(usdc_amount: float):
    """Place spread orders: Buy YES on lowest strike, NO on highest strike"""
    print("\n" + "="*60)
    print("📊 ARBITRAGE TRADING: Buy YES (Low Strike) + NO (High Strike)")
    print("="*60)
    print(f"💰 USDC Amount per Order: ${usdc_amount:.2f}")
    print(f"   Total: ${usdc_amount * 2:.2f} (${usdc_amount:.2f} per side)\n")
    
    # Discover all markets
    pm_markets, lm_markets = discover_all_markets_with_strikes()
    
    # Filter valid strikes per venue
    pm_valid = [m for m in pm_markets if m.get("strike") is not None]
    lm_valid = [m for m in lm_markets if m.get("strike") is not None]

    # REQUIREMENT: proceed only if both platforms have an hourly BTC market
    if not pm_valid or not lm_valid:
        print("❌ Requirement not met: Need active hourly BTC market on BOTH Polymarket and Limitless.")
        print(f"   Polymarket markets found: {len(pm_valid)}  |  Limitless markets found: {len(lm_valid)}")
        return

    # Pick lowest strike across both (for YES), and highest strike from the OTHER venue (for NO)
    pm_low = min(pm_valid, key=lambda m: m["strike"]) if pm_valid else None
    pm_high = max(pm_valid, key=lambda m: m["strike"]) if pm_valid else None
    lm_low = min(lm_valid, key=lambda m: m["strike"]) if lm_valid else None
    lm_high = max(lm_valid, key=lambda m: m["strike"]) if lm_valid else None

    # Determine which venue has the overall lowest strike
    overall_low_is_pm = pm_low["strike"] <= lm_low["strike"]
    if overall_low_is_pm:
        # YES on Polymarket lowest; NO must be on Limitless highest
        low_strike_market = {**pm_low, "exchange": "polymarket"}
        high_strike_market = {**lm_high, "exchange": "limitless"}
    else:
        # YES on Limitless lowest; NO must be on Polymarket highest
        low_strike_market = {**lm_low, "exchange": "limitless"}
        high_strike_market = {**pm_high, "exchange": "polymarket"}
    
    print(f"📈 Lowest Strike Market:")
    print(f"   Exchange: {low_strike_market['exchange'].upper()}")
    print(f"   Strike: ${low_strike_market['strike']:.2f}")
    print(f"   Title: {low_strike_market['title']}")
    print(f"   ID/Slug: {low_strike_market.get('id') or low_strike_market.get('slug')}")
    
    print(f"\n📉 Highest Strike Market:")
    print(f"   Exchange: {high_strike_market['exchange'].upper()}")
    print(f"   Strike: ${high_strike_market['strike']:.2f}")
    print(f"   Title: {high_strike_market['title']}")
    print(f"   ID/Slug: {high_strike_market.get('id') or high_strike_market.get('slug')}")
    
    # Sanity: ensure strikes are ordered properly after cross-venue enforcement
    if low_strike_market['strike'] >= high_strike_market['strike']:
        print(f"\n❌ Lowest strike ({low_strike_market['strike']:.2f}) >= Highest strike ({high_strike_market['strike']:.2f})")
        print(f"   Cannot place spread orders. All markets have same or similar strikes.")
        return
    
    print(f"\n📋 Orders to Place:")
    print(f"   1. Buy YES on {low_strike_market['exchange']} (strike ${low_strike_market['strike']:.2f}) - ${usdc_amount:.2f}")
    print(f"   2. Buy NO on {high_strike_market['exchange']} (strike ${high_strike_market['strike']:.2f}) - ${usdc_amount:.2f}")
    
    # Confirm
    try:
        confirm = input("\n❓ Confirm placing these market orders? (yes/no): ").lower()
        if confirm not in ["yes", "y"]:
            print("❌ Cancelled")
            return
    except KeyboardInterrupt:
        print("\n❌ Cancelled")
        return
    
    results = []

    # Define threaded submitters so both orders are sent in parallel
    def submit_yes_low_strike():
        try:
            if low_strike_market['exchange'] == 'polymarket':
                market_id = low_strike_market['id']
                yes_token_id, _ = get_polymarket_token_ids(market_id)
                if yes_token_id:
                    estimated_price = 0.50
                    quantity = usdc_amount / estimated_price
                    resp = place_polymarket_order(
                        market_id=market_id,
                        token_id=yes_token_id,
                        side="YES",
                        price=estimated_price,
                        quantity=quantity,
                        is_buy=True,
                        order_type="FOK"
                    )
                    results.append(("YES", low_strike_market, bool(resp)))
                else:
                    print(f"   ❌ Could not get token IDs (YES low strike)")
                    results.append(("YES", low_strike_market, False))
            else:
                market_slug = low_strike_market['slug']
                yes_token_id, _ = get_market_token_ids(market_slug)
                if yes_token_id:
                    estimated_price = 0.50
                    quantity = int(usdc_amount / estimated_price)
                    if quantity < 1:
                        quantity = 1
                    resp = place_order(
                        market_slug=market_slug,
                        token_id=yes_token_id,
                        side="YES",
                        price=estimated_price,
                        quantity=quantity,
                        is_buy=True,
                        order_type="FOK"
                    )
                    results.append(("YES", low_strike_market, bool(resp)))
                else:
                    print(f"   ❌ Could not get token IDs (YES low strike)")
                    results.append(("YES", low_strike_market, False))
        except Exception as e:
            print(f"   ❌ Error (YES low strike): {e}")
            results.append(("YES", low_strike_market, False))

    def submit_no_high_strike():
        try:
            if high_strike_market['exchange'] == 'polymarket':
                market_id = high_strike_market['id']
                _, no_token_id = get_polymarket_token_ids(market_id)
                if no_token_id:
                    estimated_price = 0.50
                    quantity = usdc_amount / estimated_price
                    resp = place_polymarket_order(
                        market_id=market_id,
                        token_id=no_token_id,
                        side="NO",
                        price=estimated_price,
                        quantity=quantity,
                        is_buy=True,
                        order_type="FOK"
                    )
                    results.append(("NO", high_strike_market, bool(resp)))
                else:
                    print(f"   ❌ Could not get token IDs (NO high strike)")
                    results.append(("NO", high_strike_market, False))
            else:
                market_slug = high_strike_market['slug']
                _, no_token_id = get_market_token_ids(market_slug)
                if no_token_id:
                    estimated_price = 0.50
                    quantity = int(usdc_amount / estimated_price)
                    if quantity < 1:
                        quantity = 1
                    resp = place_order(
                        market_slug=market_slug,
                        token_id=no_token_id,
                        side="NO",
                        price=estimated_price,
                        quantity=quantity,
                        is_buy=True,
                        order_type="FOK"
                    )
                    results.append(("NO", high_strike_market, bool(resp)))
                else:
                    print(f"   ❌ Could not get token IDs (NO high strike)")
                    results.append(("NO", high_strike_market, False))
        except Exception as e:
            print(f"   ❌ Error (NO high strike): {e}")
            results.append(("NO", high_strike_market, False))

    # Launch both submissions in parallel
    t1 = threading.Thread(target=submit_yes_low_strike, daemon=True)
    t2 = threading.Thread(target=submit_no_high_strike, daemon=True)
    t1.start(); t2.start()
    t1.join(); t2.join()
    
    # Summary
    print("\n" + "="*60)
    print("📊 ARBITRAGE ORDER SUMMARY")
    print("="*60)
    for side, market, success in results:
        status = "✅ SUCCESS" if success else "❌ FAILED"
        print(f"{status}: {side} on {market['exchange'].upper()} (Strike: ${market['strike']:.2f})")
    
    all_success = all(r[2] for r in results)
    if all_success:
        print(f"\n✅✅✅ Both spread orders placed successfully!")
    else:
        print(f"\n⚠️  Some orders failed. Check details above.")

def cancel_orders_cli(args):
    """Handle order cancellation via CLI"""
    global session_cookie, user_data
    
    if not PRIVATE_KEY:
        print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
        print("Please set it in .env file or export it:")
        print("  export PRIVATE_KEY=0x...")
        return
    
    wallet_address = get_wallet_address()
    print(f"🚀 Limitless Order Canceller")
    print(f"   Wallet Address: {wallet_address}\n")
    
    # Authenticate
    try:
        session_cookie, user_data = authenticate()
    except Exception as e:
        print(f"\n❌ Authentication failed: {e}")
        return
    
    if args.cancel:
        # Cancel specific order
        print(f"🗑️  Cancelling order: {args.cancel}\n")
        cancel_order(args.cancel)
    else:
        # Cancel all orders (optionally filtered by market)
        if args.market:
            print(f"🗑️  Cancelling all orders for market: {args.market}\n")
        else:
            print(f"🗑️  Cancelling all orders\n")
        
        confirm = "y" if args.yes else input("   Are you sure? (y/n): ")
        if confirm.lower() == "y":
            cancel_all_orders(args.market)
        else:
            print("❌ Cancellation cancelled")

def main():
    """Main function"""
    global session_cookie, user_data
    
    parser = argparse.ArgumentParser(
        description="Exchange Order Placer - Supports Limitless and Polymarket",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Auto-monitor for new Limitless markets (default behavior)
  python3 limitless_order_placer.py

  # Limitless orders
  python3 limitless_order_placer.py --exchange limitless --side YES --action buy --price 0.10 --quantity 10
  python3 limitless_order_placer.py --exchange limitless --side NO --action sell --price 0.50 --quantity 5 --market <market_slug>

  # Polymarket orders
  python3 limitless_order_placer.py --exchange polymarket --side YES --action buy --price 0.10 --quantity 10 --market <market_id>
  python3 limitless_order_placer.py --exchange polymarket --side NO --action sell --price 0.50 --quantity 5 --market <market_id> --order-type FOK

  # Place arbitrage orders (market orders)
  python3 Order_placer.py --arbitrage 10.0

  # Monitor sure_profit and place orders when threshold is reached
  python3 Order_placer.py --sureprofit 5.0 10.0 --poll-interval 0.1

  # Place a market order (FOK - Fill Or Kill, executes immediately at best price)
  python3 limitless_order_placer.py --exchange limitless --side YES --action buy --price 0.15 --quantity 20 --order-type FOK

  # Cancel a specific order
  python3 limitless_order_placer.py --cancel <order_id>

  # Cancel all orders
  python3 limitless_order_placer.py --cancel-all

  # Cancel all orders for a specific market
  python3 limitless_order_placer.py --cancel-all --market <market_slug>

  # List all orders
  python3 limitless_order_placer.py --list-orders

  # List orders for a specific market
  python3 limitless_order_placer.py --list-orders --market <market_slug>
        """
    )
    
    parser.add_argument("--side", choices=["YES", "NO", "yes", "no"], 
                       help="Token side: YES or NO")
    parser.add_argument("--action", choices=["buy", "sell", "BUY", "SELL"],
                       help="Order action: buy or sell")
    parser.add_argument("--price", type=float,
                       help="Price per share (required for limit orders, optional for market orders where it acts as maximum price limit)")
    parser.add_argument("--quantity", type=float,
                       help="Number of shares to trade (supports fractional)")
    parser.add_argument("--amount", "--buying-amount", dest="amount", type=float,
                       help="USDC amount to spend (Limitless: required for FOK BUY; optional for GTC BUY as spend amount)")
    parser.add_argument("--exchange", choices=["limitless", "polymarket"],
                       default="limitless",
                       help="Exchange to use: limitless (default) or polymarket")
    parser.add_argument("--market", type=str,
                       help="Market slug/ID (required for Polymarket, optional for Limitless - auto-detects current hourly BTC market if not provided)")
    parser.add_argument("--order-type", choices=["GTC", "FOK", "gtc", "fok"],
                       default="GTC",
                       help="Order type: GTC (limit order, default) or FOK (market order, fills immediately)")
    parser.add_argument("--arbitrage", type=float, metavar="USDC_AMOUNT",
                       help="Place arbitrage orders: YES on lowest strike (one venue) and NO on highest strike (other venue) with the same USDC amount per order (market orders)")
    parser.add_argument("--spread", type=float, metavar="USDC_AMOUNT",
                       help="[Deprecated] Use --arbitrage instead. Same behavior: market buy YES low strike + NO high strike across venues with equal USDC per side")
    parser.add_argument("--sureprofit", nargs=2, metavar=("TARGET_PROFIT", "BUY_AMOUNT"),
                       type=float,
                       help="Monitor sure_profit and place orders when threshold is reached. Requires TARGET_PROFIT (percentage) and BUY_AMOUNT (USDC per order)")
    parser.add_argument("--poll-interval", type=float, default=0.1,
                       help="Polling interval in seconds for sureprofit monitoring (default: 0.1)")
    
    # Cancellation arguments
    parser.add_argument("--cancel", type=str, metavar="ORDER_ID",
                       help="Cancel a specific order by ID")
    parser.add_argument("--cancel-all", action="store_true",
                       help="Cancel all orders (optionally filtered by --market)")
    parser.add_argument("--list-orders", action="store_true",
                       help="List all orders (optionally filtered by --market)")
    parser.add_argument("--yes", "-y", action="store_true",
                       help="Skip confirmation prompt for cancellations")
    
    args = parser.parse_args()
    
    # Handle cancellation
    if args.cancel or args.cancel_all:
        cancel_orders_cli(args)
        return
    
    # Handle arbitrage (or legacy spread) orders
    if (args.arbitrage is not None) or (args.spread is not None):
        amount = args.arbitrage if args.arbitrage is not None else args.spread
        if amount <= 0:
            print("ERROR: --arbitrage amount must be greater than 0")
            return
        
        # Authenticate if needed (for Limitless orders)
        if not PRIVATE_KEY:
            print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
            print("Required for Limitless orders in spread trading")
            return
        
        global session_cookie, user_data
        if not session_cookie or not user_data:
            try:
                session_cookie, user_data = authenticate()
            except Exception as e:
                print(f"\n❌ Authentication failed: {e}")
                return
        
        place_spread_orders(amount)
        return
    
    # Handle sureprofit monitoring
    if args.sureprofit is not None:
        target_profit, buy_amount = args.sureprofit
        poll_interval = args.poll_interval
        
        if target_profit <= 0:
            print("ERROR: --sureprofit TARGET_PROFIT must be greater than 0")
            return
        
        if buy_amount <= 0:
            print("ERROR: --sureprofit BUY_AMOUNT must be greater than 0")
            return
        
        if poll_interval <= 0:
            print("ERROR: --poll-interval must be greater than 0")
            return
        
        # Authenticate if needed (for Limitless orders)
        if not PRIVATE_KEY:
            print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
            print("Required for Limitless orders in sureprofit monitoring")
            return
        
        monitor_sureprofit(target_profit, buy_amount, poll_interval)
        return
    
    # Handle list orders
    if args.list_orders:
        if not PRIVATE_KEY:
            print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
            return
        
        wallet_address = get_wallet_address()
        print(f"📋 Limitless Orders List")
        print(f"   Wallet Address: {wallet_address}\n")
        
        try:
            session_cookie, user_data = authenticate()
        except Exception as e:
            print(f"\n❌ Authentication failed: {e}")
            return
        
        orders_data = list_orders(args.market)
        
        # Also check saved orders file
        saved_orders_file = "limitless_orders.json"
        saved_orders = []
        if os.path.exists(saved_orders_file):
            try:
                with open(saved_orders_file, "r") as f:
                    saved_orders = json.load(f)
            except:
                pass
        
        if orders_data:
            orders = []
            if isinstance(orders_data, list):
                orders = orders_data
            elif isinstance(orders_data, dict):
                orders = orders_data.get("data", orders_data.get("orders", []))
            
            if orders:
                print(f"\n📊 Found {len(orders)} active order(s) from API:\n")
                for i, order in enumerate(orders, 1):
                    order_id = order.get("id") or order.get("orderId", "?")
                    side = order.get("side", "")
                    side_name = "YES" if side == 0 or str(side) == "0" else "NO" if side == 1 or str(side) == "1" else "?"
                    action = "BUY" if order.get("side") == 0 or str(order.get("side")) == "0" else "SELL"
                    price = order.get("price", "?")
                    quantity = order.get("quantity") or order.get("takerAmount", "?")
                    market = order.get("marketSlug", order.get("market", "?"))
                    status = order.get("status", "?")
                    
                    print(f"  {i}. Order ID: {order_id}")
                    print(f"     Market: {market}")
                    print(f"     Side: {side_name} {action}")
                    print(f"     Price: ${price}")
                    print(f"     Quantity: {quantity}")
                    print(f"     Status: {status}")
                    print()
        
        # Show saved orders
        if saved_orders:
            if args.market:
                saved_orders = [o for o in saved_orders if o.get("marketSlug") == args.market]
            
            if saved_orders:
                print(f"\n📋 Found {len(saved_orders)} saved order(s) (from previous placements):\n")
                for i, order in enumerate(saved_orders, 1):
                    print(f"  {i}. Order ID: {order.get('orderId', '?')}")
                    print(f"     Market: {order.get('marketSlug', '?')}")
                    print(f"     Side: {order.get('side', '?')} {order.get('action', '?')}")
                    print(f"     Price: ${order.get('price', '?')}")
                    print(f"     Quantity: {order.get('quantity', '?')}")
                    print(f"     Placed: {order.get('timestamp', '?')}")
                    print()
        
        if not orders_data and not saved_orders:
            print("\n   No orders found")
        return
    
    # If no arguments provided, run auto-monitoring mode
    if not any([args.side, args.action, args.price, args.quantity]):
        # Auto-monitoring mode
        session_cookie = None
        user_data = None
        
        if not PRIVATE_KEY:
            print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
            print("Please set it in .env file or export it:")
            print("  export PRIVATE_KEY=0x...")
            return
        
        wallet_address = get_wallet_address()
        print(f"🚀 Limitless Order Placer Started")
        print(f"   Wallet Address: {wallet_address}")
        print(f"   Order Price: ${PRICE} ({PRICE_CENTS} cents)")
        print(f"   Order Amount: {AMOUNT} shares")
        print(f"   Total Cost per Side: ${PRICE * AMOUNT} ({int(PRICE * AMOUNT * USDC_DECIMALS)} USDC scaled)")
        print(f"   Total for Both Sides: ${PRICE * AMOUNT * 2}\n")
        
        # Authenticate
        try:
            session_cookie, user_data = authenticate()
        except Exception as e:
            print(f"\n❌ Authentication failed: {e}")
            return
        
        # Load previously seen markets
        try:
            if os.path.exists("seen_markets.json"):
                with open("seen_markets.json", "r") as f:
                    seen_market_slugs.update(json.load(f))
                    print(f"   Loaded {len(seen_market_slugs)} previously seen markets")
        except:
            pass
        
        # Check for markets that are already active on startup
        check_active_markets_on_startup()
        
        # Then wait for new markets via WebSocket
        print("\n📡 Now monitoring for new markets via WebSocket...\n")
        wait_for_new_btc_hourly_market()
    else:
        # Manual order placement mode
        # Validate required arguments
        if not args.side:
            parser.error("--side is required for manual orders (YES or NO)")
        if not args.action:
            parser.error("--action is required for manual orders (buy or sell)")
        
        # Price validation depends on order type
        order_type = args.order_type.upper() if args.order_type else "GTC"
        # For Limitless FOK, price must not be provided at all
        if (args.exchange or "limitless").lower() == "limitless" and order_type == "FOK" and args.price is not None:
            parser.error("--price is not allowed for Limitless FOK orders; use --amount for BUY or --quantity for SELL")
        if order_type == "GTC" and args.price is None:
            parser.error("--price is required for limit orders (GTC). Use --order-type FOK for market orders.")
        
        # For non-Limitless FOK or general validation, ensure positive price if provided
        if args.price is not None and args.price <= 0:
            parser.error("--price must be greater than 0")
        
        # Quantity/amount validation depends on exchange, side, and order type
        exch = (args.exchange or "limitless").lower()
        act = args.action.lower()
        if exch == "limitless":
            if act == "buy":
                if order_type == "FOK":
                    # Require amount; price is disallowed above
                    if args.amount is None:
                        parser.error("--amount (or --buying-amount) is required for Limitless FOK BUY")
                    if args.amount is not None and args.amount <= 0:
                        parser.error("--amount must be greater than 0")
                else:  # GTC BUY
                    if args.quantity is None and args.amount is None:
                        parser.error("--quantity (USDC amount) or --amount is required for Limitless GTC BUY")
                    if args.quantity is not None and args.quantity <= 0:
                        parser.error("--quantity must be greater than 0")
                    if args.amount is not None and args.amount <= 0:
                        parser.error("--amount must be greater than 0")
            else:  # SELL
                if args.amount is not None:
                    parser.error("--amount is not allowed for Limitless SELL orders; use --quantity (share amount)")
                if args.quantity is None:
                    parser.error("--quantity (share amount) is required for Limitless SELL orders")
                if args.quantity <= 0:
                    parser.error("--quantity must be greater than 0")
        else:
            # Polymarket validation depends on order type and action
            act = args.action.lower()
            if order_type == "FOK":
                if act == "buy":
                    # FOK buy: require amount (USDC), not quantity
                    if args.amount is None:
                        parser.error("--amount (USDC) is required for Polymarket FOK BUY orders")
                    if args.amount is not None and args.amount <= 0:
                        parser.error("--amount must be greater than 0")
                else:
                    # FOK sell: require quantity (shares), not amount
                    if args.quantity is None:
                        parser.error("--quantity (shares) is required for Polymarket FOK SELL orders")
                    if args.quantity <= 0:
                        parser.error("--quantity must be greater than 0")
            else:
                # GTC orders: require both price and quantity
                if args.price is None:
                    parser.error("--price is required for Polymarket GTC orders")
                if args.quantity is None:
                    parser.error("--quantity is required for Polymarket GTC orders")
                if args.price is not None and args.price <= 0:
                    parser.error("--price must be greater than 0")
                if args.quantity <= 0:
                    parser.error("--quantity must be greater than 0")
        
        # Direct order placement
        exchange = args.exchange.lower() if args.exchange else "limitless"
        
        if exchange == "polymarket":
            # Polymarket order placement
            if not POLYMARKET_AVAILABLE:
                print("ERROR: py-clob-client not installed")
                print("Install it with: pip install git+https://github.com/Polymarket/py-clob-client.git")
                return
            
            if not POLYMARKET_PRIVATE_KEY:
                print("ERROR: POLYMARKET_PRIVATE_KEY or PRIVATE_KEY environment variable not set")
                return
            
            # Get market ID
            market_id = args.market
            if not market_id:
                print("🔍 Finding current hourly BTC market on Polymarket...")
                market = find_current_polymarket_hourly_btc_market()
                if not market:
                    print("⚠️  No active hourly BTC market found. Please specify --market <market_id>")
                    return
                market_id = market.get("id")
                print(f"   Found market: {market.get('title')}")
            
            # Get token IDs
            yes_token_id, no_token_id = get_polymarket_token_ids(market_id)
            if not yes_token_id or not no_token_id:
                print(f"❌ Could not fetch token IDs for market: {market_id}")
                return
            
            side_name = args.side.upper()
            is_buy = args.action.lower() == "buy"
            token_id = yes_token_id if side_name == "YES" else no_token_id
            
            # For FOK orders, use direct parameters
            if order_type == "FOK":
                if is_buy:
                    # FOK buy: price parameter is USDC amount
                    if args.amount is None:
                        parser.error("--amount (USDC) is required for Polymarket FOK BUY orders")
                    price = float(args.amount)
                    quantity = 0  # Not used for FOK buy
                else:
                    # FOK sell: quantity parameter is shares
                    if args.quantity is None:
                        parser.error("--quantity (shares) is required for Polymarket FOK SELL orders")
                    price = 0  # Not used for FOK sell
                    quantity = float(args.quantity)
            else:
                # GTC orders use price and quantity as before
                if args.price is None:
                    parser.error("--price is required for Polymarket GTC orders")
                if args.quantity is None:
                    parser.error("--quantity is required for Polymarket GTC orders")
                price = float(args.price)
                quantity = float(args.quantity)
            
            # Place the order
            result = place_polymarket_order(
                market_id=market_id,
                token_id=token_id,
                side=side_name,
                price=price,
                quantity=quantity,
                is_buy=is_buy,
                order_type=order_type
            )
            
            if result:
                print(f"\n✅ Order placed successfully!")
            else:
                print(f"\n❌ Order failed")
        
        else:
            # Limitless order placement
            if not PRIVATE_KEY:
                print("ERROR: PRIVATE_KEY or LIMITLESS_WALLET_PRIVATE_KEY environment variable not set")
                return
            
            # Authenticate
            try:
                session_cookie, user_data = authenticate()
            except Exception as e:
                print(f"\n❌ Authentication failed: {e}")
                return
            
            # Get market slug
            market_slug = args.market
            if not market_slug:
                print("🔍 Finding current hourly BTC market...")
                market = find_current_btc_hourly_market()
                if not market:
                    print("❌ No active hourly BTC market found. Please specify --market <market_slug>")
                    return
                market_slug = market.get("slug")
                print(f"   Found market: {market.get('title') or market.get('name')}")
            
            # Get token IDs
            yes_token_id, no_token_id = get_market_token_ids(market_slug)
            if not yes_token_id or not no_token_id:
                print(f"❌ Could not fetch token IDs for market: {market_slug}")
                return
            
            side_name = args.side.upper()
            is_buy = args.action.lower() == "buy"
            token_id = yes_token_id if side_name == "YES" else no_token_id
            
            # Map parameters for Limitless
            if is_buy and order_type == "FOK":
                mapped_price = float(args.amount)
                mapped_quantity = 1
            elif is_buy and order_type == "GTC":
                mapped_price = float(args.price)
                mapped_quantity = float(args.quantity) if args.amount is None else float(args.amount)
            else:
                # SELL
                mapped_price = float(args.price) if args.price is not None else 0.0
                mapped_quantity = float(args.quantity) if args.quantity is not None else 1.0
            
            # Place the order
            result = place_order(
                market_slug=market_slug,
                token_id=token_id,
                side=side_name,
                price=mapped_price,
                quantity=mapped_quantity,
                is_buy=is_buy,
                order_type=order_type
            )
            
            if result:
                print(f"\n✅ Order placed successfully!")
            else:
                print(f"\n❌ Order failed")

if __name__ == "__main__":
    main()
