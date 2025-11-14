#!/usr/bin/env python3
"""
===============================================================================
POLYMARKET TRADING CLI
===============================================================================

WHAT THIS FILE DOES:
--------------------
Polymarket-specific command-line interface for prediction market trading.
Provides all Polymarket trading functionality:
• Market search and discovery
• Order placement and management
• BTC hourly market detection
• Price monitoring and tracking

WHO USES THIS:
-------------
• Polymarket traders
• Automated trading systems
• Market researchers
• Multi-exchange arbitrage traders

HOW TO USE:
----------
Called from main CLI with --exchange polymarket
./poly --exchange polymarket markets --search "bitcoin"
./poly --exchange polymarket btc-hourly --show-prices
./poly --exchange polymarket place-limit --token-id [TOKEN] --price 0.55 --size 10 --side BUY
===============================================================================
"""

import sys
import argparse
from pathlib import Path

# Add shared modules to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "shared"))

# Import Polymarket modules (relative imports)
from .get_markets import PolymarketMarketsAPI
from .polymarket_order_placer import PolymarketOrderPlacer

# Import shared utilities
from shared.utils import resolve_token_alias

class PolymarketCLI:
    """Polymarket-specific CLI implementation."""
    
    def __init__(self):
        self.markets_api = PolymarketMarketsAPI()
        self.order_placer = PolymarketOrderPlacer()
    
    def run(self, args=None):
        """Run the Polymarket CLI with given arguments."""
        parser = self.create_parser()
        parsed_args = parser.parse_args(args)
        
        # Execute the appropriate command
        if hasattr(parsed_args, 'func'):
            parsed_args.func(parsed_args)
        else:
            parser.print_help()
    
    def create_parser(self):
        """Create the argument parser for Polymarket commands."""
        parser = argparse.ArgumentParser(
            prog="poly --exchange polymarket",
            description="Polymarket Trading Commands"
        )
        
        subparsers = parser.add_subparsers(dest='command', help='Available commands')
        
        # Markets command
        markets_parser = subparsers.add_parser('markets', help='Search and browse markets')
        markets_parser.add_argument('--search', required=True, help='Search term for markets')
        markets_parser.add_argument('--limit', type=int, default=10, help='Number of results (default: 10)')
        markets_parser.add_argument('--show-tokens', action='store_true', help='Show token IDs')
        markets_parser.set_defaults(func=self.cmd_markets)
        
        # Get market command
        get_market_parser = subparsers.add_parser('get-market', help='Get specific market details')
        get_market_parser.add_argument('--market-id', required=True, help='Market ID')
        get_market_parser.add_argument('--show-tokens', action='store_true', help='Show token IDs')
        get_market_parser.set_defaults(func=self.cmd_get_market)
        
        # Get price command
        price_parser = subparsers.add_parser('get-price', help='Get current price')
        price_parser.add_argument('--token-id', required=True, help='Token ID')
        price_parser.add_argument('--show-orderbook', action='store_true', help='Show order book')
        price_parser.set_defaults(func=self.cmd_get_price)
        
        # Place limit order (size is always in number of shares for both BUY/SELL)
        limit_parser = subparsers.add_parser('place-limit', help='Place limit order')
        limit_parser.add_argument('--token-id', required=True, help='Token ID')
        limit_parser.add_argument('--price', type=float, required=True, help='Limit price per share')
        limit_parser.add_argument('--shares', type=float, required=True, help='Number of shares to buy/sell')
        limit_parser.add_argument('--side', choices=['BUY', 'SELL'], required=True, help='Order side')
        limit_parser.set_defaults(func=self.cmd_place_limit)
        
        # Place market order (different units for BUY vs SELL)
        market_parser = subparsers.add_parser('place-market', help='Place market order')
        market_parser.add_argument('--token-id', required=True, help='Token ID')
        market_parser.add_argument('--usdc-amount', type=float, required=False, 
                                 help='USDC amount to spend (for BUY orders)')
        market_parser.add_argument('--shares', type=float, required=False, 
                                 help='Number of shares to sell (for SELL orders)')
        market_parser.add_argument('--side', choices=['BUY', 'SELL'], required=True, 
                                 help='Order side (BUY uses --usdc-amount, SELL uses --shares)')
        market_parser.set_defaults(func=self.cmd_place_market)
        
        # Orders command
        orders_parser = subparsers.add_parser('orders', help='Manage orders')
        orders_parser.add_argument('--list', action='store_true', help='List orders')
        orders_parser.add_argument('--active-only', action='store_true', help='Show only active orders')
        orders_parser.set_defaults(func=self.cmd_orders)
        
        # Cancel order
        cancel_parser = subparsers.add_parser('cancel', help='Cancel order')
        cancel_parser.add_argument('--order-id', required=True, help='Order ID to cancel')
        cancel_parser.set_defaults(func=self.cmd_cancel)
        
        # BTC hourly command
        btc_parser = subparsers.add_parser('btc-hourly', help='Find BTC hourly market')
        btc_parser.add_argument('--show-prices', action='store_true', help='Show current prices')
        btc_parser.add_argument('--tokens-only', action='store_true', help='Show only token IDs')
        btc_parser.set_defaults(func=self.cmd_btc_hourly)
        
        return parser
    
    def cmd_markets(self, args):
        """Handle markets command."""
        markets = self.markets_api.search_markets(args.search, args.limit)
        
        if not markets:
            print(f"❌ No markets found for '{args.search}'")
            return
        
        print(f"🔍 Markets matching '{args.search}':")
        print("=" * 70)
        
        for i, market in enumerate(markets, 1):
            question = market.get('question', 'N/A')
            volume = market.get('volume24hr', 0)
            liquidity = market.get('liquidity', 0)
            
            # Convert to float if they're strings
            try:
                volume = float(volume) if volume else 0
            except (ValueError, TypeError):
                volume = 0
            try:
                liquidity = float(liquidity) if liquidity else 0
            except (ValueError, TypeError):
                liquidity = 0
            
            print(f"{i}. {question}")
            print(f"   Vol: ${volume:,.0f}")
            print(f"   Liq: ${liquidity:,.0f}")
            
            if args.show_tokens:
                tokens = market.get('clobTokenIds', [])
                if tokens:
                    print(f"   Tokens: {tokens[:2]}")  # Show first 2 tokens
            
            print()
    
    def cmd_get_market(self, args):
        """Handle get-market command."""
        market = self.markets_api.get_market_by_id(args.market_id)
        
        if not market:
            print(f"❌ Market {args.market_id} not found")
            return
        
        print(f"📊 Market Details:")
        print(f"Question: {market.get('question', 'N/A')}")
        print(f"End Date: {market.get('endDate', 'N/A')}")
        
        # Convert to float for formatting
        volume = market.get('volume24hr', 0)
        liquidity = market.get('liquidity', 0)
        try:
            volume = float(volume) if volume else 0
        except (ValueError, TypeError):
            volume = 0
        try:
            liquidity = float(liquidity) if liquidity else 0
        except (ValueError, TypeError):
            liquidity = 0
            
        print(f"Volume: ${volume:,.0f}")
        print(f"Liquidity: ${liquidity:,.0f}")
        
        if args.show_tokens:
            tokens = market.get('clobTokenIds', [])
            print(f"Tokens: {tokens}")
    
    def cmd_get_price(self, args):
        """Handle get-price command."""
        # Resolve token alias if necessary
        token_id = resolve_token_alias(args.token_id)
        price = self.order_placer.get_price(token_id)
        
        if price is None:
            print(f"❌ Could not get price for token {args.token_id}")
            return
        
        print(f"💰 Current Price: ${price:.4f}")
        
        if args.show_orderbook:
            try:
                orderbook = self.order_placer.get_orderbook(token_id)
                print("\n📊 Order Book:")
                
                # Handle different orderbook structures
                if hasattr(orderbook, 'bids') and hasattr(orderbook, 'asks'):
                    # OrderBookSummary object
                    bids = orderbook.bids[:5] if orderbook.bids else []
                    asks = orderbook.asks[:5] if orderbook.asks else []
                elif isinstance(orderbook, dict):
                    # Dictionary format
                    bids = orderbook.get('bids', [])[:5]
                    asks = orderbook.get('asks', [])[:5]
                else:
                    # Unknown format
                    print(f"  ℹ️  Orderbook type: {type(orderbook)}")
                    print(f"  ℹ️  Orderbook data: {orderbook}")
                    bids = []
                    asks = []
                
                # Display bids (buy orders)
                if bids:
                    print("  🔴 Bids (Buy Orders):")
                    for i, bid in enumerate(bids, 1):
                        if hasattr(bid, 'price') and hasattr(bid, 'size'):
                            price = float(bid.price)
                            size = float(bid.size)
                        elif isinstance(bid, dict):
                            price = float(bid.get('price', 0))
                            size = float(bid.get('size', 0))
                        else:
                            continue
                        print(f"    {i}. ${price:.4f} x {size:.1f}")
                else:
                    print("  🔴 No bids available")
                
                # Display asks (sell orders)
                if asks:
                    print("  🟢 Asks (Sell Orders):")
                    for i, ask in enumerate(asks, 1):
                        if hasattr(ask, 'price') and hasattr(ask, 'size'):
                            price = float(ask.price)
                            size = float(ask.size)
                        elif isinstance(ask, dict):
                            price = float(ask.get('price', 0))
                            size = float(ask.get('size', 0))
                        else:
                            continue
                        print(f"    {i}. ${price:.4f} x {size:.1f}")
                else:
                    print("  🟢 No asks available")
                    
            except Exception as e:
                print(f"⚠️  Could not fetch orderbook: {e}")
    
    def cmd_place_limit(self, args):
        """Handle place-limit command."""
        try:
            # Resolve token alias if necessary
            token_id = resolve_token_alias(args.token_id)
            
            # Get market details for confirmation
            try:
                market = self.markets_api.get_market_by_id(token_id)
                if not market:
                    print(f"⚠️  Could not fetch market details for token {token_id}")
                    print(f"📊 Token ID: {token_id}")
                    print(f"📈 Side: {args.side}")
                    print(f"💰 Price: ${args.price:.4f}")
                    print(f"📊 Size: {args.size:.1f} shares")
                    print("=" * 60)
                else:
                    # Show detailed confirmation
                    print(f"\n📋 ORDER CONFIRMATION")
                    print("=" * 60)
                    print(f"📊 Market: {market.get('question', 'N/A')}")
                    print(f"🔗 Token ID: {token_id}")
                    print(f"📈 Side: {args.side}")
                    print(f"💰 Price: ${args.price:.4f}")
                    print(f"📊 Size: {args.size:.1f} shares")
                    print(f"🎯 Type: LIMIT ORDER")
                    print(f"💵 Value: ${args.price * args.size:.2f}")
                    print(f"👤 Account: {self.order_placer.client.address}")
                    print("=" * 60)
            except Exception as e:
                print(f"⚠️  Could not fetch market details: {e}")
                print(f"📊 Token ID: {token_id}")
                print(f"📈 Side: {args.side}")
                print(f"💰 Price: ${args.price:.4f}")
                print(f"📊 Size: {args.size:.1f} shares")
                print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.side.upper()} limit order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing order...")
            
            order = self.order_placer.place_limit_order(
                token_id, args.price, args.size, args.side
            )
            print(f"✅ Limit order placed successfully!")
            print(f"Order ID: {order.get('orderId', 'N/A')}")
            
        except Exception as e:
            print(f"❌ Failed to place order: {e}")
    
    def cmd_place_market(self, args):
        """Handle place-market command."""
        try:
            # Validate arguments based on order side
            if args.side == 'BUY' and args.usdc_amount is None:
                raise ValueError("Please specify --usdc-amount for BUY orders")
            elif args.side == 'SELL' and args.shares is None:
                raise ValueError("Please specify --shares for SELL orders")
            elif args.side == 'BUY' and args.usdc_amount <= 0:
                raise ValueError("USDC amount must be positive")
            elif args.side == 'SELL' and args.shares <= 0:
                raise ValueError("Number of shares must be positive")
            
            # Resolve token alias if necessary
            token_id = resolve_token_alias(args.token_id)
            
            # Calculate amount for the API call
            amount = args.usdc_amount if args.side == 'BUY' else args.shares
            
            # Get market details for confirmation
            try:
                market = self.markets_api.get_market_by_id(token_id)
                if not market:
                    print(f"⚠️  Could not fetch market details for token {token_id}")
                    print(f"📊 Token ID: {token_id}")
                    print(f"📈 Side: {args.side}")
                    if args.side == 'BUY':
                        print(f"💵 USDC Amount: ${args.usdc_amount:.2f}")
                    else:
                        print(f"📊 Shares to Sell: {args.shares}")
                    print(f"🎯 Type: MARKET ORDER")
                    print("=" * 60)
                else:
                    # Show detailed confirmation
                    print(f"\n📋 MARKET ORDER CONFIRMATION")
                    print("=" * 60)
                    print(f"📊 Market: {market.get('question', 'N/A')}")
                    print(f"🔗 Token ID: {token_id}")
                    print(f"📈 Side: {args.side}")
                    if args.side == 'BUY':
                        print(f"💵 USDC Amount: ${args.usdc_amount:.2f}")
                    else:
                        print(f"📊 Shares to Sell: {args.shares}")
                    print(f"🎯 Type: MARKET ORDER (immediate execution)")
                    print(f"👤 Account: {self.order_placer.client.address}")
                    print("")
                    print(f"⚠️  Market orders execute immediately at best available price")
                    print(f"⚠️  Price may differ from current market price due to slippage")
                    print("=" * 60)
            except Exception as e:
                print(f"⚠️  Could not fetch market details: {e}")
                print(f"📊 Token ID: {token_id}")
                print(f"📈 Side: {args.side}")
                if args.side == 'BUY':
                    print(f"💵 USDC Amount: ${args.usdc_amount:.2f}")
                else:
                    print(f"📊 Shares to Sell: {args.shares}")
                print(f"🎯 Type: MARKET ORDER")
                print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.side.upper()} market order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing market order...")
            
            order = self.order_placer.place_market_order(
                token_id, amount, args.side
            )
            print(f"✅ Market order placed successfully!")
            print(f"Order ID: {order.get('orderId', 'N/A')}")
            
        except Exception as e:
            print(f"❌ Failed to place order: {e}")
    
    def cmd_orders(self, args):
        """Handle orders command."""
        try:
            orders = self.order_placer.get_orders()
            
            if not orders:
                print("📋 No orders found")
                return
            
            print("📋 Your Orders:")
            print("=" * 50)
            
            for order in orders:
                if args.active_only and order.get('status') != 'OPEN':
                    continue
                
                print(f"ID: {order.get('orderId', 'N/A')}")
                print(f"Token: {order.get('tokenId', 'N/A')}")
                print(f"Side: {order.get('side', 'N/A')}")
                print(f"Price: ${order.get('price', 0):.4f}")
                print(f"Size: {order.get('size', 0):.0f}")
                print(f"Status: {order.get('status', 'N/A')}")
                print()
        except Exception as e:
            print(f"❌ Failed to get orders: {e}")
    
    def cmd_cancel(self, args):
        """Handle cancel command."""
        try:
            result = self.order_placer.cancel_order(args.order_id)
            print(f"✅ Order {args.order_id} cancelled successfully!")
        except Exception as e:
            print(f"❌ Failed to cancel order: {e}")
    
    def cmd_btc_hourly(self, args):
        """Handle btc-hourly command with detailed market information."""
        print("🔍 Finding current BTC hourly 'Up or Down' market with full details...")
        
        # Get comprehensive market details
        details = self.markets_api.get_btc_hourly_market_details()
        
        if not details:
            print("❌ No active BTC hourly market found")
            print("This could mean:")
            print("  - No BTC hourly markets are currently active")
            print("  - All current hourly markets have expired")
            print("  - Market format has changed")
            print("  - API connectivity issues")
            return
        
        # Import the detailed print function
        from .get_markets import print_btc_hourly_market_details
        print_btc_hourly_market_details(details)
        
        # Additional CLI-specific features
        if args.tokens_only:
            print(f"\n🎯 Token IDs Only:")
            print(f"YES/UP Token:   {details.get('yes_token_id', 'N/A')}")
            print(f"NO/DOWN Token:  {details.get('no_token_id', 'N/A')}")
            return
        
        if args.show_prices:
            try:
                yes_token = details.get('yes_token_id')
                no_token = details.get('no_token_id')
                
                if yes_token and no_token:
                    yes_price = self.order_placer.get_price(yes_token)
                    no_price = self.order_placer.get_price(no_token)
                    
                    print(f"\n💰 Live Market Prices:")
                    print(f"  YES/UP:   ${yes_price:.4f} ({yes_price*100:.1f}%)")
                    print(f"  NO/DOWN:  ${no_price:.4f} ({no_price*100:.1f}%)")
                    
                    # Calculate spread
                    spread = abs(yes_price - no_price)
                    print(f"  Spread:   ${spread:.4f} ({spread*100:.1f}%)")
                else:
                    print("⚠️  Token IDs not available for price fetching")
            except Exception as e:
                print(f"⚠️  Could not fetch live prices: {e}")
