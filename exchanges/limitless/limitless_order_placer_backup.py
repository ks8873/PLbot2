"""
===============================================================================
LIMITLESS EXCHANGE ORDER EXECUTION ENGINE
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file handles all order placement and trading operations on Limitless Exchange.
It's your trading engine that:
• Places buy/sell orders (limit or market orders)
• Gets real-time prices and order book data
• Manages order tracking and cancellation
• Handles account balance and positions
• Connects to Limitless Exchange CLOB API with EIP-712 signing

WHO USES THIS:
-------------
• The CLI system uses this to execute all trades
• Automated trading bots and algorithms
• Portfolio management systems
• Anyone needing programmatic trading access

HOW TO USE:
----------
placer = LimitlessOrderPlacer()
placer.authenticate()                              # Authenticate with wallet
price = placer.get_price(market_slug)              # Get current price
placer.place_order(market_slug, 0.55, 10, "BUY")   # Place order
orders = placer.get_user_orders(market_slug)       # List your orders

EXAMPLE:
-------
To buy $10 of YES at $0.55:
1. placer = LimitlessOrderPlacer()
2. placer.authenticate()
3. placer.place_order("market-slug", 0.55, 10, "BUY")
4. Check order status: placer.get_user_orders("market-slug")

SECURITY:
---------
Uses your wallet private key from .env file for signing.
Never share your private keys or credentials!
===============================================================================
"""

import os
import logging
import time
import requests
from typing import Optional, Dict, List, Tuple
from dotenv import load_dotenv
from eth_account import Account
from eth_account.messages import encode_defunct

# Constants matching the working implementation
USDC_DECIMALS = 1000000  # USDC has 6 decimals
SHARE_DECIMALS = 10 ** 18  # Shares are 18-decimal tokens on Limitless

# Try to import EIP-712 signing utilities
try:
    from eth_account.messages import encode_typed_data
except ImportError:
    try:
        from eth_account.messages import encode_structured_data as encode_typed_data
    except ImportError:
        print("Warning: EIP-712 signing not available. Please install eth-account>=0.10.0")
        encode_typed_data = None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()


class LimitlessOrderPlacer:
    """
    A class to handle Limitless Exchange order placement operations.
    
    Supports:
    - Limit orders (buy/sell at specific price)
    - Market orders (immediate execution with FOK)
    - Order management (cancel, view open orders)
    - Market data retrieval
    - EIP-712 signature-based authentication
    """
    
    # Contract addresses on Base mainnet (chain ID 8453)
    CLOB_ADDRESS = "0xa4409D988CA2218d956BeEFD3874100F444f0DC3"
    NEGRISK_ADDRESS = "0x5a38afc17F7E97ad8d6C547ddb837E40B4aEDfC6"
    USDC_ADDRESS = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
    
    # API configuration
    API_BASE_URL = "https://api.limitless.exchange"
    CHAIN_ID = 8453  # Base mainnet
    USDC_DECIMALS = 6
    
    # EIP-712 Order Types
    ORDER_TYPES = {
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
    
    def __init__(
        self,
        private_key: Optional[str] = None,
        chain_id: int = 8453
    ):
        """
        Initialize the Limitless Order Placer.
        
        Args:
            private_key: Your wallet's private key (0x...)
            chain_id: Blockchain chain ID (8453 for Base mainnet)
        """
        self.chain_id = chain_id
        self.private_key = private_key or os.getenv("LIMITLESS_PRIVATE_KEY")
        self.session_cookie = None
        self.account = None
        self.owner_id = None
        
        if not self.private_key:
            raise ValueError(
                "Private key is required. Set LIMITLESS_PRIVATE_KEY in .env or pass as parameter."
            )
        
        # Ensure private key has 0x prefix
        if not self.private_key.startswith("0x"):
            self.private_key = "0x" + self.private_key
        
        # Initialize account from private key
        self.account = Account.from_key(self.private_key)
        logger.info(f"Initialized with address: {self.account.address}")
        
        # Setup HTTP session
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'LimitlessTerminal/1.0'
        })
    
    def authenticate(self) -> Dict:
        """
        Authenticate with Limitless Exchange API.
        
        Returns:
            User data dictionary
        """
        logger.info("Authenticating with Limitless Exchange...")
        
        # Step 1: Get signing message
        signing_message = self._get_signing_message()
        logger.info(f"Signing message: {signing_message[:50]}...")
        
        # Step 2: Sign the message
        message = encode_defunct(text=signing_message)
        signature = self.account.sign_message(message)
        sig_hex = signature.signature.hex()
        if not sig_hex.startswith("0x"):
            sig_hex = "0x" + sig_hex
        
        # Step 3: Login with signature
        hex_message = "0x" + signing_message.encode("utf-8").hex()
        
        headers = {
            'x-account': self.account.address,
            'x-signing-message': hex_message,
            'x-signature': sig_hex,
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        
        response = requests.post(
            f"{self.API_BASE_URL}/auth/login",
            headers=headers,
            json={"client": "eoa"}
        )
        
        if response.status_code == 200:
            self.session_cookie = response.cookies.get('limitless_session')
            user_data = response.json()
            self.owner_id = user_data.get('id')
            self.user_data = user_data  # Store user_data for later use
            
            # Update session with cookie
            self.session.cookies.set('limitless_session', self.session_cookie)
            
            logger.info(f"✅ Authenticated as: {user_data.get('account')}")
            return user_data
        else:
            raise Exception(f"Authentication failed: {response.status_code} - {response.text}")
    
    def _get_signing_message(self) -> str:
        """Get signing message from API."""
        response = requests.get(f"{self.API_BASE_URL}/auth/signing-message")
        if response.status_code == 200:
            return response.text
        else:
            raise Exception(f"Failed to get signing message: {response.status_code}")
    
    def get_orderbook(self, market_slug: str) -> Optional[Dict]:
        """
        Get the orderbook for a market.
        
        Args:
            market_slug: Market slug identifier
            
        Returns:
            Orderbook with bids and asks
        """
        url = f"{self.API_BASE_URL}/markets/{market_slug}/orderbook"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching orderbook: {e}")
            return None
    
    def get_price(self, market_slug: str, side: str = "BUY") -> Optional[float]:
        """
        Get the current price for a market.
        
        Args:
            market_slug: Market slug identifier
            side: "BUY" or "SELL"
            
        Returns:
            Current price as a decimal (0.01 to 0.99)
        """
        orderbook = self.get_orderbook(market_slug)
        if not orderbook:
            return None
        
        try:
            if side.upper() == "BUY":
                # For buying, we look at the best ask (lowest sell price)
                asks = orderbook.get('asks', [])
                if asks:
                    return float(asks[0].get('price', 0))
            else:
                # For selling, we look at the best bid (highest buy price)
                bids = orderbook.get('bids', [])
                if bids:
                    return float(bids[0].get('price', 0))
            
            # Fallback to midpoint or last trade price
            midpoint = orderbook.get('adjustedMidpoint')
            if midpoint:
                return float(midpoint)
            
            last_price = orderbook.get('lastTradePrice')
            if last_price:
                return float(last_price)
            
            return None
        except Exception as e:
            logger.error(f"Error parsing price: {e}")
            return None
    
    def place_limit_order(
        self,
        market_slug: str,
        price: float,
        amount: float,
        side: str = "BUY",  # "BUY" or "SELL" - order direction
        share_type: str = "YES",  # "YES" or "NO" - token type (from user)
        order_type: str = "GTC"
    ) -> Dict:
        """
        Place a limit order on Limitless Exchange (simple, working implementation).
        
        Args:
            market_slug: Market slug identifier
            price: Price per share in dollars (e.g., 0.65 for $0.65)
            amount: Number of shares to trade
            side: "BUY" or "SELL" - order direction (from user)
            share_type: "YES" or "NO" - token type (from user)
            order_type: "GTC" (Good-Til-Cancelled) or "FOK" (Fill-Or-Kill)
            
        Returns:
            Order response dictionary
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        if not encode_typed_data:
            raise Exception("EIP-712 signing not available. Install eth-account>=0.10.0")
        
        logger.info(f"Placing {order_type} order: {share_type} {side.upper()} {amount} shares @ ${price:.2f} on {market_slug}")
        
        # Step 1: Get market details
        market = self._get_market(market_slug)
        if not market:
            raise Exception(f"Market not found: {market_slug}")
        
        # Step 2: Determine token ID and contract based on user's share_type choice
        token_id, verifying_contract = self._get_trading_details(market, side, share_type)
        
        # Step 3: Get user fee rate
        fee_rate_bps = self._get_user_fee_rate()
        logger.info(f"User fee rate: {fee_rate_bps} bps")
        
        # Step 4: Create order parameters
        order_params = self._create_order_params(
            token_id=token_id,
            price=price,
            amount=amount,  # Number of shares for limit orders
            side=side,
            order_type=order_type,
            fee_rate_bps=fee_rate_bps
        )
        
        # Step 5: Sign the order with EIP-712
        signed_order = self._sign_order(order_params, verifying_contract)
        
        # Step 6: Submit the order
        return self._submit_order(
            order=signed_order,
            market_slug=market_slug,
            order_type=order_type,
            price=price if order_type == "GTC" else None
        )
    
    def place_market_order(
        self,
        market_slug: str,
        amount: float,
        side: str = "BUY",  # "BUY" or "SELL" - order direction
        share_type: str = "YES"  # "YES" or "NO" - token type (from user)
    ) -> Dict:
        """
        Place a market order on Limitless Exchange (simple, working implementation).
        Market orders execute immediately with infinite slippage (takerAmount=1 for FOK).
        
        Args:
            market_slug: Market slug identifier
            amount: For BUY: USDC amount to spend. For SELL: Number of shares to sell
            side: "BUY" or "SELL" - order direction (from user)
            share_type: "YES" or "NO" - token type (from user)
            
        Returns:
            Order response dictionary
        """
        logger.info(f"Placing market order (FOK): {share_type} {side.upper()} ${amount:.2f} with infinite slippage")
        
        # For market orders, use FOK with proper amount calculation
        if side.upper() == "BUY":
            # BUY: amount is USDC to spend
            return self.place_limit_order(
                market_slug=market_slug,
                price=amount,  # For FOK, price parameter is the USDC amount to spend
                amount=amount,  # For FOK, amount is also the USDC amount
                side=side,
                share_type=share_type,
                order_type="FOK"
            )
        else:
            # SELL: amount is number of shares to sell
            return self.place_limit_order(
                market_slug=market_slug,
                price=0,  # Price not used for FOK market sell
                amount=amount,  # Number of shares to sell
                side=side,
                share_type=share_type,
                order_type="FOK"
            )
    
    def place_order(
        self,
        market_slug: str,
        price: float,
        amount: float,
        side: str = "BUY",  # "BUY" or "SELL" - order direction
        share_type: str = "YES",  # "YES" or "NO" - token type (from user)
        order_type: str = "GTC"
    ) -> Dict:
        """
        Place an order on Limitless Exchange (legacy method for backwards compatibility).
        Use place_limit_order() or place_market_order() instead.
        
        Args:
            market_slug: Market slug identifier
            price: Price per share (0.01 to 0.99)
            amount: Amount in USDC to spend (for BUY) or shares to sell (for SELL)
            side: "BUY" or "SELL" - order direction (from user)
            share_type: "YES" or "NO" - token type (from user)
            order_type: "GTC" (Good-Til-Cancelled) or "FOK" (Fill-Or-Kill)
            
        Returns:
            Order response dictionary
        """
        return self.place_limit_order(
            market_slug=market_slug,
            price=price,
            amount=amount,
            side=side,
            share_type=share_type,
            order_type=order_type
        )
    
    def _get_user_fee_rate(self) -> int:
        """
        Get the user's fee rate from authenticated session (matching working script).
        
        Returns:
            Fee rate in basis points (bps)
        """
        if not self.session_cookie:
            # If not authenticated, return 0 as default
            return 0
        
        try:
            # Use the authenticated session to get user data
            response = self.session.get(f"{self.API_BASE_URL}/auth/me")
            if response.status_code == 200:
                user_data = response.json()
                fee_rate = user_data.get("rank", {}).get("feeRateBps", 0)
                logger.info(f"Fetched fee rate from API: {fee_rate} bps")
                return fee_rate
            else:
                logger.warning(f"Failed to fetch user data: {response.status_code}")
                # Try using the cached user_data from authentication
                if hasattr(self, 'user_data'):
                    fee_rate = self.user_data.get("rank", {}).get("feeRateBps", 0)
                    logger.info(f"Using cached fee rate: {fee_rate} bps")
                    return fee_rate
        except Exception as e:
            logger.error(f"Error fetching fee rate: {e}")
            # Try using the cached user_data from authentication
            if hasattr(self, 'user_data'):
                fee_rate = self.user_data.get("rank", {}).get("feeRateBps", 0)
                logger.info(f"Using cached fee rate: {fee_rate} bps")
                return fee_rate
        
        return 0  # Default fee rate
    
    def _get_market(self, market_slug: str) -> Optional[Dict]:
        """Get market details by slug."""
        url = f"{self.API_BASE_URL}/markets/{market_slug}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching market: {e}")
            return None
    
    def _get_trading_details(
        self,
        market: Dict,
        side: str,
        share_type: str = "YES"
    ) -> Tuple[str, str]:
        """
        Extract token ID and contract address for trading (matching the working implementation).
        
        Args:
            market: Market data dictionary
            side: "BUY" or "SELL" - order direction (kept for CLI compatibility)
            share_type: "YES" or "NO" token type
            
        Returns:
            (token_id, verifying_contract_address)
        """
        # Determine if CLOB or NegRisk market
        trade_type = market.get('tradeType', 'clob')
        
        if trade_type == 'clob':
            verifying_contract = self.CLOB_ADDRESS
        else:
            verifying_contract = self.NEGRISK_ADDRESS
        
        # Get token IDs from market data (matching the working implementation)
        tokens = market.get('tokens', {})
        yes_token_id = tokens.get("yes") or tokens.get("YES")
        no_token_id = tokens.get("no") or tokens.get("NO")
        
        if not yes_token_id or not no_token_id:
            raise Exception("Market does not have valid token IDs")
        
        # Select the correct token based on share type
        if share_type.upper() == "YES":
            token_id = str(yes_token_id)
        elif share_type.upper() == "NO":
            token_id = str(no_token_id)
        else:
            raise Exception(f"Invalid share type: {share_type}. Must be YES or NO")
        
        return token_id, verifying_contract
    
    def _create_order_params(
        self,
        token_id: str,
        price: float,
        amount: float,
        side: str,
        order_type: str = "GTC",
        fee_rate_bps: int = 0
    ) -> Dict:
        """
        Construct order payload for Limitless API (simple, working implementation).
        
        Args:
            token_id: Token ID for YES or NO
            price: Price per share (for GTC) or USDC amount (for FOK)
            amount: Number of shares (GTC) or USDC amount (FOK)
            side: "BUY" or "SELL"
            order_type: "GTC" for limit order, "FOK" for market order
            fee_rate_bps: User's fee rate in basis points
        """
        # Convert side to boolean
        is_buy = side.upper() == "BUY"
        
        # Calculate amounts based on order type and side
        if is_buy:
            # BUY orders
            if order_type == "FOK":
                # Market BUY: makerAmount = USDC amount * 10^6, takerAmount = 1
                maker_amount = round(price * 1000000)  # USDC amount * 10^6
                taker_amount = 1  # Infinite slippage
            else:
                # Limit BUY: makerAmount = USDC amount * 10^6, takerAmount = shares * 10^6
                maker_amount = round(price * amount * 1000000)  # USDC amount * 10^6
                taker_amount = round(amount * 1000000)  # shares * 10^6
            order_side = 0
        else:
            # SELL orders
            if order_type == "FOK":
                # Market SELL: makerAmount = shares * 10^6, takerAmount = 1
                maker_amount = round(amount * 1000000)  # shares * 10^6
                taker_amount = 1  # Infinite slippage
            else:
                # Limit SELL: makerAmount = shares * 10^6, takerAmount = USDC amount * 10^6
                maker_amount = round(amount * 1000000)  # shares * 10^6
                taker_amount = round(price * amount * 1000000)  # USDC amount * 10^6
            order_side = 1
        
        # Convert tokenId to uint256 (must be integer, not string)
        try:
            token_id_int = int(token_id) if isinstance(token_id, str) else token_id
        except (ValueError, TypeError):
            raise Exception(f"Invalid tokenId: {token_id}")
        
        # Construct order payload (matching working implementation)
        salt = int(time.time() * 1000) + (24 * 60 * 60 * 1000)
        
        order_params = {
            "salt": salt,
            "maker": self.account.address,
            "signer": self.account.address,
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
        
        return order_params
    
    def _sign_order(self, order_params: Dict, verifying_contract: str) -> Dict:
        """Sign order using EIP-712 (matching the working implementation)."""
        
        # Official Limitless EIP-712 domain (from API documentation)
        domain = {
            "name": "Limitless CTF Exchange",
            "version": "1",
            "chainId": self.CHAIN_ID,
            "verifyingContract": verifying_contract
        }
        
        # Convert payload for signing: tokenId and expiration must be integers
        message_data = dict(order_params)
        message_data['tokenId'] = int(order_params['tokenId'])
        message_data['expiration'] = int(order_params['expiration']) if order_params['expiration'] else 0
        
        # Use encode_typed_data and sign_message (matching the working implementation)
        encoded_message = encode_typed_data(domain, self.ORDER_TYPES, message_data)
        signed_message = self.account.sign_message(encoded_message)
        
        signature = signed_message.signature.hex()
        if not signature.startswith("0x"):
            signature = "0x" + signature
        
        # Return order with signature
        return {
            **order_params,
            "signature": signature
        }
    
    def _submit_order(self, order: Dict, market_slug: str, order_type: str, price: Optional[float] = None) -> Dict:
        """Submit signed order to API (matching the working implementation)."""
        
        if not self.owner_id:
            raise Exception("Owner ID not set. Authenticate first.")
        
        url = f"{self.API_BASE_URL}/orders"
        
        # Build order submission; include price only for GTC
        order_submission = {
            "order": {
                **order,
            },
            "ownerId": self.owner_id,
            "orderType": order_type,
            "marketSlug": market_slug,
        }
        
        # Only add price for GTC orders (not FOK)
        if order_type == "GTC" and price is not None:
            order_submission["order"]["price"] = price
        
        # Debug: Print order payload (remove sensitive data)
        print(f"  📤 Order payload structure:")
        print(f"     - salt: {order['salt']}")
        print(f"     - tokenId: {order['tokenId']}")
        print(f"     - makerAmount: {order['makerAmount']}")
        print(f"     - takerAmount: {order['takerAmount']}")
        print(f"     - expiration: {order['expiration']}")
        print(f"     - feeRateBps: {order['feeRateBps']}")
        print(f"     - side: {order['side']} ({'BUY' if order['side'] == 0 else 'SELL'})")
        print(f"     - signatureType: {order['signatureType']}")
        if order_type == "GTC":
            print(f"     - price: {price}")
        sig_display = order['signature'][2:] if order['signature'].startswith('0x') else order['signature']
        print(f"     - signature: 0x{sig_display[:10]}...")
        print(f"  📦 Full submission payload:")
        print(f"     - ownerId: {self.owner_id}")
        print(f"     - orderType: {order_type}")
        print(f"     - marketSlug: {market_slug}")
        
        try:
            response = self.session.post(url, json=order_submission)
            response.raise_for_status()
            result = response.json()
            logger.info("✅ Order placed successfully!")
            return result
        except Exception as e:
            logger.error(f"❌ Order placement failed: {e}")
            if hasattr(e, 'response') and e.response:
                logger.error(f"Response status: {e.response.status_code}")
                logger.error(f"Response text: {e.response.text}")
                # Try to parse JSON error for more details
                try:
                    error_json = e.response.json()
                    logger.error(f"Error details: {error_json}")
                    # Print the error details in a more readable format
                    if 'error' in error_json:
                        print(f"\n❌ API Error: {error_json['error']}")
                    if 'message' in error_json:
                        print(f"❌ API Message: {error_json['message']}")
                    if 'details' in error_json:
                        print(f"❌ API Details: {error_json['details']}")
                except:
                    print(f"\n❌ Raw API Response: {e.response.text}")
            raise
    
    def get_user_orders(self, market_slug: str) -> List[Dict]:
        """
        Get user's orders for a specific market.
        
        Args:
            market_slug: Market slug identifier
            
        Returns:
            List of user orders
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        url = f"{self.API_BASE_URL}/markets/{market_slug}/user-orders"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            result = response.json()
            return result.get('orders', [])
        except Exception as e:
            logger.error(f"Error fetching user orders: {e}")
            return []
    
    def cancel_order(self, order_id: str) -> Dict:
        """
        Cancel a specific order.
        
        Args:
            order_id: Order ID to cancel
            
        Returns:
            Response dictionary
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        url = f"{self.API_BASE_URL}/orders/{order_id}"
        
        try:
            response = self.session.delete(url)
            response.raise_for_status()
            logger.info(f"✅ Order {order_id} cancelled")
            return response.json()
        except Exception as e:
            logger.error(f"Error cancelling order: {e}")
            raise
    
    def cancel_all_orders(self, market_slug: str) -> Dict:
        """
        Cancel all orders in a specific market.
        
        Args:
            market_slug: Market slug identifier
            
        Returns:
            Response dictionary
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        url = f"{self.API_BASE_URL}/orders/all/{market_slug}"
        
        try:
            response = self.session.delete(url)
            response.raise_for_status()
            logger.info(f"✅ All orders cancelled for {market_slug}")
            return response.json()
        except Exception as e:
            logger.error(f"Error cancelling all orders: {e}")
            raise
    
    def place_order_cli(
        self,
        market_slug: str,
        side: str,  # "YES" or "NO"
        action: str,  # "buy" or "sell"
        price: float,
        quantity: int,
        order_type: str = "GTC"
    ) -> Dict:
        """
        Place an order using CLI-style parameters (matching the working implementation).
        
        Args:
            market_slug: Market slug identifier
            side: "YES" or "NO" - which token to trade
            action: "buy" or "sell" - buy or sell action
            price: Price per share (0.01 to 0.99)
            quantity: Number of shares to trade
            order_type: "GTC" for limit order, "FOK" for market order
            
        Returns:
            Order response dictionary
        """
        # Convert CLI parameters to internal format
        side_internal = action.upper()  # BUY/SELL
        
        # For CLI, we need to determine the correct market slug for the specific token
        if side.upper() == "YES":
            token_market_slug = market_slug
        else:
            token_market_slug = market_slug
        
        logger.info(f"CLI Order: {action.upper()} {quantity} {side} @ ${price:.4f} on {market_slug}")
        
        # Use the standard place_limit_order method
        return self.place_limit_order(
            market_slug=token_market_slug,
            price=price,
            amount=quantity,  # For CLI, quantity is the number of shares
            side=side_internal,
            order_type=order_type
        )
    
    def get_positions(self) -> Dict:
        """
        Get user's positions.
        
        Returns:
            Portfolio positions
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        url = f"{self.API_BASE_URL}/portfolio/positions"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching positions: {e}")
            return {}
    
    def get_trades(self) -> List[Dict]:
        """
        Get user's trade history.
        
        Returns:
            List of trades
        """
        if not self.session_cookie:
            raise Exception("Not authenticated. Call authenticate() first.")
        
        url = f"{self.API_BASE_URL}/portfolio/trades"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching trades: {e}")
            return []


def main():
    """
    Example usage of the LimitlessOrderPlacer class.
    
    Before running:
    1. Create a .env file with:
       LIMITLESS_PRIVATE_KEY=your_private_key_here
    
    2. Get your private key from your wallet (MetaMask, etc.)
    
    3. Get market slugs from the Markets API
    """
    
    # Initialize the order placer
    placer = LimitlessOrderPlacer()
    
    # Authenticate
    print("\n=== Authenticating ===")
    try:
        user_data = placer.authenticate()
        print(f"Authenticated as: {user_data.get('account')}")
    except Exception as e:
        print(f"Authentication failed: {e}")
        return
    
    # Example market slug (replace with actual market)
    example_market_slug = "your-market-slug-here"
    
    # Example: Get current price
    print("\n=== Getting Market Price ===")
    try:
        buy_price = placer.get_price(example_market_slug, side="BUY")
        sell_price = placer.get_price(example_market_slug, side="SELL")
        print(f"Buy Price: ${buy_price}")
        print(f"Sell Price: ${sell_price}")
    except Exception as e:
        print(f"Error getting price: {e}")
    
    # Example: Get user orders
    print("\n=== Getting User Orders ===")
    try:
        orders = placer.get_user_orders(example_market_slug)
        print(f"Open Orders: {len(orders)}")
        for order in orders[:5]:
            print(f"  Order ID: {order.get('id')}")
            print(f"  Side: {order.get('side')}")
            print(f"  Price: ${order.get('price')}")
            print(f"  Quantity: {order.get('quantity')}")
            print()
    except Exception as e:
        print(f"Error getting orders: {e}")
    
    # Example: Get positions
    print("\n=== Getting Positions ===")
    try:
        positions = placer.get_positions()
        print(f"Positions: {positions}")
    except Exception as e:
        print(f"Error getting positions: {e}")


if __name__ == "__main__":
    main()
