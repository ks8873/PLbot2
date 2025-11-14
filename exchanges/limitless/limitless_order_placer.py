import requests
import time
import os
import logging
from typing import Dict, Optional, List
from eth_account import Account
from eth_account.messages import encode_defunct, encode_typed_data

# Setup logging
logger = logging.getLogger(__name__)

class LimitlessOrderPlacer:
    """
    Simple Limitless Exchange order placer (working implementation).
    Based on the proven 111-line script that works perfectly.
    """
    
    # API configuration
    API_BASE_URL = "https://api.limitless.exchange"
    CLOB_ADDRESS = "0xa4409D988CA2218d956BeEFD3874100F444f0DC3"
    
    # EIP-712 Order Types
    ORDER_TYPES = {
        "Order": [
            {"name": "salt", "type": "uint256"}, {"name": "maker", "type": "address"}, {"name": "signer", "type": "address"},
            {"name": "taker", "type": "address"}, {"name": "tokenId", "type": "uint256"}, {"name": "makerAmount", "type": "uint256"},
            {"name": "takerAmount", "type": "uint256"}, {"name": "expiration", "type": "uint256"}, {"name": "nonce", "type": "uint256"},
            {"name": "feeRateBps", "type": "uint256"}, {"name": "side", "type": "uint8"}, {"name": "signatureType", "type": "uint8"}
        ]
    }
    
    def __init__(self, private_key: Optional[str] = None):
        """Initialize with private key."""
        self.private_key = private_key or os.getenv("LIMITLESS_PRIVATE_KEY")
        if not self.private_key:
            raise ValueError("Private key required. Set LIMITLESS_PRIVATE_KEY in .env")
        
        if not self.private_key.startswith("0x"):
            self.private_key = "0x" + self.private_key
        
        self.account = Account.from_key(self.private_key)
        self.session_cookie = None
        self.user_data = None
        self.owner_id = None
        
        # Setup session
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'LimitlessTerminal/1.0'
        })
        
        logger.info(f"Initialized with address: {self.account.address}")
    
    def authenticate(self) -> Dict:
        """Authenticate with Limitless Exchange."""
        logger.info("Authenticating with Limitless Exchange...")
        
        # Get signing message
        signing_message = self._get_signing_message()
        logger.info(f"Signing message: {signing_message[:50]}...")
        
        # Sign message
        message = encode_defunct(text=signing_message)
        signature = self.account.sign_message(message)
        sig_hex = signature.signature.hex()
        if not sig_hex.startswith("0x"):
            sig_hex = "0x" + sig_hex
        
        # Login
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
            self.user_data = response.json()
            self.owner_id = self.user_data.get('id')
            
            # Update session with cookie
            self.session.cookies.set('limitless_session', self.session_cookie)
            
            logger.info(f"✅ Authenticated as: {self.user_data.get('account')}")
            return self.user_data
        else:
            raise Exception(f"Authentication failed: {response.status_code} - {response.text}")
    
    def _get_signing_message(self) -> str:
        """Get signing message from API."""
        response = requests.get(f"{self.API_BASE_URL}/auth/signing-message")
        if response.status_code == 200:
            return response.text
        else:
            raise Exception(f"Failed to get signing message: {response.status_code}")
    
    def _get_market(self, market_slug: str) -> Optional[Dict]:
        """Get market details by slug."""
        response = self.session.get(f"{self.API_BASE_URL}/markets/{market_slug}")
        if response.status_code == 200:
            return response.json()
        return None
    
    def _get_trading_details(self, market: Dict, side: str, share_type: str) -> tuple:
        """Get token ID and contract for trading."""
        # Get token IDs from market data (matching the working simple script structure)
        tokens = market.get('tokens', {})
        
        # Handle both dict and list formats
        if isinstance(tokens, dict):
            yes_token_id = tokens.get("yes") or tokens.get("YES")
            no_token_id = tokens.get("no") or tokens.get("NO")
        else:
            # List format - use positionIds
            position_ids = market.get('positionIds', [])
            if len(position_ids) >= 2:
                yes_token_id = position_ids[0]
                no_token_id = position_ids[1]
            elif len(tokens) >= 2:
                yes_token_id = tokens[0].get('tokenId')
                no_token_id = tokens[1].get('tokenId')
            else:
                raise Exception("Market does not have valid token IDs")
        
        if not yes_token_id:
            raise Exception("Market does not have valid YES token ID")
        
        # Select the correct token based on share type
        if share_type.upper() == "YES":
            token_id = str(yes_token_id)
        elif share_type.upper() == "NO":
            token_id = str(no_token_id) if no_token_id else str(yes_token_id)
        else:
            raise Exception(f"Invalid share type: {share_type}. Must be YES or NO")
        
        return token_id, self.CLOB_ADDRESS
    
    def create_order_payload(self, maker_addr: str, token_id: str, maker_amt: int, taker_amt: int, fee_bps: int) -> Dict:
        """Create order payload."""
        salt = int(time.time() * 1000) + (24 * 60 * 60 * 1000)
        return {
            "salt": salt, "maker": maker_addr, "signer": maker_addr, 
            "taker": "0x0000000000000000000000000000000000000000",
            "tokenId": str(token_id), "makerAmount": maker_amt, "takerAmount": taker_amt, 
            "expiration": "0", "nonce": 0, "feeRateBps": fee_bps, "side": 0, "signatureType": 0
        }
    
    def get_eip712_domain(self) -> Dict:
        """Get EIP-712 domain."""
        return {
            "name": "Limitless CTF Exchange", "version": "1", "chainId": 8453,
            "verifyingContract": self.CLOB_ADDRESS
        }
    
    def sign_order(self, order: Dict) -> str:
        """Sign order with EIP-712."""
        # Convert payload for signing: tokenId must be integer
        message_data = dict(order)
        message_data['tokenId'] = int(order['tokenId'])
        
        domain_data = self.get_eip712_domain()
        encoded = encode_typed_data(domain_data, self.ORDER_TYPES, message_data)
        signature = self.account.sign_message(encoded).signature.hex()
        
        if not signature.startswith("0x"):
            signature = "0x" + signature
        
        return signature
    
    def place_limit_order(self, market_slug: str, price: float, amount: float, side: str = "BUY", share_type: str = "YES") -> Dict:
        """
        Place a limit order.
        
        Args:
            market_slug: Market slug identifier
            price: Price per share in dollars (e.g., 0.65 for $0.65)
            amount: Number of shares to trade
            side: "BUY" or "SELL"
            share_type: "YES" or "NO"
        
        Returns:
            Order response dictionary
        """
        if not self.session_cookie:
            self.authenticate()
        
        logger.info(f"Placing GTC order: {share_type} {side.upper()} {amount} shares @ ${price:.2f} on {market_slug}")
        
        # Get market details
        market = self._get_market(market_slug)
        if not market:
            raise Exception(f"Market not found: {market_slug}")
        
        # Get token ID
        token_id, _ = self._get_trading_details(market, side, share_type)
        
        # Calculate amounts
        if side.upper() == "BUY":
            maker_amount = round(price * amount * 1000000)  # USDC amount * 10^6
            taker_amount = round(amount * 1000000)  # shares * 10^6
            order_side = 0
        else:
            maker_amount = round(amount * 1000000)  # shares * 10^6
            taker_amount = round(price * amount * 1000000)  # USDC amount * 10^6
            order_side = 1
        
        # Create order
        fee_rate = self.user_data.get("rank", {}).get("feeRateBps", 0)
        order = self.create_order_payload(self.account.address, token_id, maker_amount, taker_amount, fee_rate)
        order["side"] = order_side  # Set correct side
        
        # Sign order
        signature = self.sign_order(order)
        
        # Submit order
        full_order = {
            "order": {**order, "price": price, "signature": signature},
            "ownerId": self.owner_id, "orderType": "GTC", "marketSlug": market_slug
        }
        
        headers = {"cookie": f"limitless_session={self.session_cookie}", "Content-Type": "application/json", "Accept": "application/json"}
        response = requests.post(f"{self.API_BASE_URL}/orders", headers=headers, json=full_order)
        
        if response.status_code in [200, 201]:
            logger.info("✅ Order placed successfully!")
            return response.json()
        else:
            logger.error(f"❌ Order placement failed: {response.status_code} - {response.text}")
            raise Exception(f"Order placement failed: {response.status_code} - {response.text}")
    
    def place_market_order(self, market_slug: str, usdc_amount: float = None, shares_amount: float = None, side: str = "BUY", share_type: str = "YES") -> Dict:
        """
        Place a market order (immediate execution).
        
        Args:
            market_slug: Market slug identifier
            usdc_amount: USDC amount to spend (for BUY orders only)
            shares_amount: Number of shares to sell (for SELL orders only)
            side: "BUY" or "SELL"
            share_type: "YES" or "NO"
        
        Returns:
            Order response dictionary
        """
        if not self.session_cookie:
            self.authenticate()
        
        # Validate parameters
        if side.upper() == "BUY" and usdc_amount is None:
            raise Exception("BUY orders require --usdc parameter")
        if side.upper() == "SELL" and shares_amount is None:
            raise Exception("SELL orders require --shares parameter")
        
        # Set amount for logging
        amount_for_log = usdc_amount if usdc_amount is not None else shares_amount
        logger.info(f"Placing market order (FOK): {share_type} {side.upper()} {amount_for_log} with infinite slippage")
        
        # Get market details
        market = self._get_market(market_slug)
        if not market:
            raise Exception(f"Market not found: {market_slug}")
        
        # Get token ID
        token_id, _ = self._get_trading_details(market, side, share_type)
        
        # Calculate amounts for market order (takerAmount = 1 for infinite slippage)
        if side.upper() == "BUY":
            maker_amount = round(usdc_amount * 1000000)  # USDC amount * 10^6
            taker_amount = 1  # Infinite slippage
            order_side = 0
        else:  # SELL
            maker_amount = round(shares_amount * 1000000)  # Number of shares * 10^6
            taker_amount = 1  # Infinite slippage
            order_side = 1
        
        # Create order
        fee_rate = self.user_data.get("rank", {}).get("feeRateBps", 0)
        order = self.create_order_payload(self.account.address, token_id, maker_amount, taker_amount, fee_rate)
        order["side"] = order_side  # Set correct side
        
        # Sign order
        signature = self.sign_order(order)
        
        # Submit order (no price for FOK market orders)
        full_order = {
            "order": {**order, "signature": signature},
            "ownerId": self.owner_id, "orderType": "FOK", "marketSlug": market_slug
        }
        
        headers = {"cookie": f"limitless_session={self.session_cookie}", "Content-Type": "application/json", "Accept": "application/json"}
        response = requests.post(f"{self.API_BASE_URL}/orders", headers=headers, json=full_order)
        
        if response.status_code in [200, 201]:
            logger.info("✅ Market order placed successfully!")
            return response.json()
        else:
            logger.error(f"❌ Market order placement failed: {response.status_code} - {response.text}")
            raise Exception(f"Market order placement failed: {response.status_code} - {response.text}")
    
    # Legacy method for compatibility
    def place_order(self, market_slug: str, price: float, amount: float, side: str = "BUY", share_type: str = "YES", order_type: str = "GTC") -> Dict:
        """Legacy method - use place_limit_order or place_market_order instead."""
        if order_type.upper() == "FOK":
            return self.place_market_order(market_slug, amount, side, share_type)
        else:
            return self.place_limit_order(market_slug, price, amount, side, share_type)
