"""
===============================================================================
POLYMARKET ORDER EXECUTION ENGINE
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file handles all order placement and trading operations on Polymarket.
It's your trading engine that:
• Places buy/sell orders (limit or market orders)
• Gets real-time prices and order book data
• Manages order tracking and cancellation
• Handles account balance and positions
• Connects to Polymarket's CLOB (Central Limit Order Book) API

WHO USES THIS:
-------------
• The CLI system uses this to execute all trades
• Automated trading bots and algorithms
• Portfolio management systems
• Anyone needing programmatic trading access

HOW TO USE:
----------
placer = PolymarketOrderPlacer()
price = placer.get_price(token_id)                # Get current price
placer.place_limit_order(token_id, 0.55, 10, BUY) # Place limit order
placer.place_market_order(token_id, 25, BUY)      # Place market order
orders = placer.get_orders()                      # List your orders

EXAMPLE:
-------
To buy $10 of YES at $0.55 in the BTC hourly market:
1. placer = PolymarketOrderPlacer()
2. placer.place_limit_order(yes_token_id, 0.55, 10, "BUY")
3. Check order status: placer.get_orders()

SECURITY:
---------
Uses your Polymarket API credentials from .env file.
Never share your private keys or API credentials!
===============================================================================
"""

import os
import logging
from typing import Optional, Dict, List
from dotenv import load_dotenv

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import (
    OrderArgs,
    MarketOrderArgs,
    OrderType,
    OpenOrderParams,
    BookParams
)
from py_clob_client.order_builder.constants import BUY, SELL

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()


class PolymarketOrderPlacer:
    """
    A class to handle Polymarket order placement operations.
    
    Supports:
    - Limit orders (buy/sell at specific price)
    - Market orders (immediate execution)
    - Order management (cancel, view open orders)
    - Market data retrieval
    """
    
    def __init__(
        self,
        private_key: Optional[str] = None,
        funder_address: Optional[str] = None,
        signature_type: Optional[int] = None,
        chain_id: int = 137,
        host: str = "https://clob.polymarket.com"
    ):
        """
        Initialize the Polymarket Order Placer.
        
        Args:
            private_key: Your wallet's private key (from reveal.polymarket.com or wallet)
            funder_address: Address that holds your funds (proxy address for email/browser wallets)
            signature_type: 
                0 = EOA (MetaMask, hardware wallet - direct control)
                1 = Email/Magic wallet (delegated signing)
                2 = Browser wallet proxy (proxy contract)
            chain_id: Blockchain chain ID (137 for Polygon mainnet)
            host: CLOB API endpoint
            
        Note: For signature types:
            - If using email login (Magic): Use signature_type=1
            - If using browser wallet (MetaMask as proxy): Use signature_type=2
            - If using EOA directly (MetaMask direct, hardware wallet): Use signature_type=0
        """
        self.host = host
        self.chain_id = chain_id
        self.private_key = private_key or os.getenv("POLYMARKET_PRIVATE_KEY")
        self.funder_address = funder_address or os.getenv("POLYMARKET_FUNDER_ADDRESS")
        self.signature_type = signature_type or int(os.getenv("POLYMARKET_SIGNATURE_TYPE", "1"))
        
        if not self.private_key:
            raise ValueError(
                "Private key is required. Set POLYMARKET_PRIVATE_KEY in .env or pass as parameter."
            )
        
        # Initialize the client
        if self.funder_address:
            logger.info(f"Initializing client with proxy wallet (signature_type={self.signature_type})")
            self.client = ClobClient(
                self.host,
                key=self.private_key,
                chain_id=self.chain_id,
                signature_type=self.signature_type,
                funder=self.funder_address
            )
        else:
            logger.info("Initializing client with EOA")
            self.client = ClobClient(
                self.host,
                key=self.private_key,
                chain_id=self.chain_id
            )
        
        # Set API credentials
        logger.info("Setting API credentials...")
        self.client.set_api_creds(self.client.create_or_derive_api_creds())
        logger.info("Client initialized successfully!")
    
    def place_limit_order(
        self,
        token_id: str,
        price: float,
        size: float,
        side: str = "BUY",
        order_type: OrderType = OrderType.GTC
    ) -> Dict:
        """
        Place a limit order (buy/sell at a specific price).
        
        Args:
            token_id: Token ID of the market outcome (get from Markets API)
            price: Price per share (0.01 to 0.99 for binary markets)
            size: Number of shares to buy/sell
            side: "BUY" or "SELL"
            order_type: Order type (GTC, GTD, FOK, FAK)
                - GTC: Good-Til-Cancelled (remains until filled or cancelled)
                - GTD: Good-Til-Date (active until specified date)
                - FOK: Fill-Or-Kill (must fill completely immediately or cancel)
                - FAK: Fill-And-Kill (fill what's available immediately, cancel rest)
            
        Returns:
            Response dictionary with order details
            
        Example:
            response = placer.place_limit_order(
                token_id="114304586861386186441621124384163963092522056897081085884483958561365015034812",
                price=0.55,
                size=10.0,
                side="BUY"
            )
        """
        logger.info(f"Placing limit order: {side} {size} shares @ ${price} for token {token_id}")
        
        side_const = BUY if side.upper() == "BUY" else SELL
        
        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side=side_const
        )
        
        # Create and sign the order
        signed_order = self.client.create_order(order_args)
        
        # Post the order
        response = self.client.post_order(signed_order, order_type)
        
        logger.info(f"Order placed: {response}")
        return response
    
    def place_market_order(
        self,
        token_id: str,
        amount: float,
        side: str = "BUY",
        order_type: OrderType = OrderType.FOK
    ) -> Dict:
        """
        Place a market order (buy/sell at current market price).
        
        Args:
            token_id: Token ID of the market outcome
            amount: Dollar amount to spend (for BUY) or number of shares to sell (for SELL)
            side: "BUY" or "SELL"
            order_type: FOK (Fill-Or-Kill) or FAK (Fill-And-Kill) recommended for market orders
            
        Returns:
            Response dictionary with order details
            
        Example:
            response = placer.place_market_order(
                token_id="114304586861386186441621124384163963092522056897081085884483958561365015034812",
                amount=25.0,
                side="BUY"
            )
        """
        logger.info(f"Placing market order: {side} ${amount} for token {token_id}")
        
        side_const = BUY if side.upper() == "BUY" else SELL
        
        market_order_args = MarketOrderArgs(
            token_id=token_id,
            amount=amount,
            side=side_const,
            order_type=order_type
        )
        
        # Create and sign the market order
        signed_order = self.client.create_market_order(market_order_args)
        
        # Post the order
        response = self.client.post_order(signed_order, order_type)
        
        logger.info(f"Market order placed: {response}")
        return response
    
    def get_open_orders(self, token_id: Optional[str] = None) -> List[Dict]:
        """
        Get all open orders for the account.
        
        Args:
            token_id: Optional token ID to filter orders for a specific market
            
        Returns:
            List of open orders
        """
        logger.info("Fetching open orders...")
        params = OpenOrderParams()
        orders = self.client.get_orders(params)
        
        if token_id:
            orders = [o for o in orders if o.get("asset_id") == token_id]
        
        logger.info(f"Found {len(orders)} open orders")
        return orders
    
    def cancel_order(self, order_id: str) -> Dict:
        """
        Cancel a specific order by ID.
        
        Args:
            order_id: The order ID to cancel
            
        Returns:
            Response dictionary
        """
        logger.info(f"Cancelling order {order_id}...")
        response = self.client.cancel(order_id)
        logger.info(f"Order cancelled: {response}")
        return response
    
    def cancel_all_orders(self) -> Dict:
        """
        Cancel all open orders.
        
        Returns:
            Response dictionary
        """
        logger.info("Cancelling all orders...")
        response = self.client.cancel_all()
        logger.info(f"All orders cancelled: {response}")
        return response
    
    def get_market_price(self, token_id: str, side: str = "BUY") -> float:
        """
        Get the current market price for a token.
        
        Args:
            token_id: Token ID to get price for
            side: "BUY" or "SELL"
            
        Returns:
            Current price
        """
        price_response = self.client.get_price(token_id, side=side.upper())
        # Handle both dict and float responses
        if isinstance(price_response, dict):
            price = float(price_response.get('price', 0))
        else:
            price = float(price_response)
        logger.info(f"Current {side} price for {token_id}: ${price}")
        return price
    
    def get_price(self, token_id: str) -> float:
        """
        Get the current price for a token (using midpoint price).
        
        Args:
            token_id: Token ID to get price for
            
        Returns:
            Current price
        """
        return self.get_midpoint_price(token_id)
    
    def get_midpoint_price(self, token_id: str) -> float:
        """
        Get the midpoint price (average of bid and ask) for a token.
        
        Args:
            token_id: Token ID to get midpoint for
            
        Returns:
            Midpoint price
        """
        midpoint_response = self.client.get_midpoint(token_id)
        # Handle both dict and float responses
        if isinstance(midpoint_response, dict):
            midpoint = float(midpoint_response.get('mid', 0))
        else:
            midpoint = float(midpoint_response)
        logger.info(f"Midpoint price for {token_id}: ${midpoint}")
        return midpoint
    
    def get_orderbook(self, token_id: str) -> Dict:
        """
        Get the full orderbook for a token.
        
        Args:
            token_id: Token ID to get orderbook for
            
        Returns:
            Orderbook with bids and asks
        """
        logger.info(f"Fetching orderbook for {token_id}...")
        orderbook = self.client.get_order_book(token_id)
        return orderbook
    
    def get_markets(self, limit: int = 10) -> List[Dict]:
        """
        Get simplified market data.
        
        Args:
            limit: Number of markets to return
            
        Returns:
            List of market data
        """
        logger.info(f"Fetching {limit} markets...")
        markets = self.client.get_simplified_markets()
        return markets.get("data", [])[:limit]
    
    def get_user_trades(self) -> List[Dict]:
        """
        Get historical trades for the authenticated user.
        
        Returns:
            List of trade history
        """
        logger.info("Fetching user trades...")
        trades = self.client.get_trades()
        logger.info(f"Found {len(trades)} trades")
        return trades
    
    def get_balance(self) -> Dict:
        """
        Get account balance information.
        
        Returns:
            Balance information
        """
        logger.info("Fetching account balance...")
        # This would typically call a balance endpoint
        # For now, we'll note that balance checking might require additional API calls
        logger.warning("Balance checking not directly available in basic client")
        return {}


def main():
    """
    Example usage of the PolymarketOrderPlacer class.
    
    Before running:
    1. Create a .env file with:
       POLYMARKET_PRIVATE_KEY=your_private_key_here
       POLYMARKET_FUNDER_ADDRESS=your_funder_address_here (if using proxy wallet)
    
    2. Get your private key from:
       - Email wallet: https://reveal.magic.link/polymarket
       - Browser wallet: Export from your wallet extension
    
    3. Get token IDs from the Markets API:
       https://docs.polymarket.com/developers/gamma-markets-api/get-markets
    """
    
    # Initialize the order placer
    # Signature type is read from POLYMARKET_SIGNATURE_TYPE in .env
    placer = PolymarketOrderPlacer()
    
    # Example: Get market data
    print("\n=== Fetching Markets ===")
    markets = placer.get_markets(limit=5)
    for market in markets:
        print(f"Market: {market.get('question', 'N/A')}")
        print(f"  Slug: {market.get('slug', 'N/A')}")
        print()
    
    # Example token ID (replace with actual token ID)
    example_token_id = "YOUR_TOKEN_ID_HERE"
    
    # Example: Get current price
    print("\n=== Getting Market Price ===")
    try:
        buy_price = placer.get_market_price(example_token_id, side="BUY")
        sell_price = placer.get_market_price(example_token_id, side="SELL")
        midpoint = placer.get_midpoint_price(example_token_id)
        print(f"Buy Price: ${buy_price}")
        print(f"Sell Price: ${sell_price}")
        print(f"Midpoint: ${midpoint}")
    except Exception as e:
        print(f"Error getting price: {e}")
    
    # Example: Place a limit order (UNCOMMENT TO USE)
    """
    print("\n=== Placing Limit Order ===")
    response = placer.place_limit_order(
        token_id=example_token_id,
        price=0.55,  # Price per share
        size=10.0,   # Number of shares
        side="BUY",
        order_type=OrderType.GTC
    )
    print(f"Order Response: {response}")
    """
    
    # Example: Place a market order (UNCOMMENT TO USE)
    """
    print("\n=== Placing Market Order ===")
    response = placer.place_market_order(
        token_id=example_token_id,
        amount=25.0,  # Dollar amount
        side="BUY",
        order_type=OrderType.FOK
    )
    print(f"Market Order Response: {response}")
    """
    
    # Example: Get open orders
    print("\n=== Getting Open Orders ===")
    try:
        open_orders = placer.get_open_orders()
        print(f"Open Orders: {len(open_orders)}")
        for order in open_orders[:5]:  # Show first 5
            print(f"  Order ID: {order.get('id')}")
            print(f"  Price: ${order.get('price')}")
            print(f"  Size: {order.get('original_size')}")
            print()
    except Exception as e:
        print(f"Error getting orders: {e}")
    
    # Example: Cancel an order (UNCOMMENT TO USE)
    """
    if open_orders:
        order_id = open_orders[0]['id']
        print(f"\n=== Cancelling Order {order_id} ===")
        cancel_response = placer.cancel_order(order_id)
        print(f"Cancel Response: {cancel_response}")
    """
    
    # Example: Get trade history
    print("\n=== Getting Trade History ===")
    try:
        trades = placer.get_user_trades()
        print(f"Total Trades: {len(trades)}")
        for trade in trades[:3]:  # Show first 3
            print(f"  Trade: {trade.get('side')} @ ${trade.get('price')}")
    except Exception as e:
        print(f"Error getting trades: {e}")


if __name__ == "__main__":
    main()
