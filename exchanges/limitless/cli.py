#!/usr/bin/env python3
"""
===============================================================================
LIMITLESS TRADING CLI
===============================================================================

WHAT THIS FILE DOES:
--------------------
Limitless Exchange command-line interface for decentralized prediction market trading.
Provides all Limitless trading functionality:
• Market search and discovery
• Order placement and management
• Price monitoring and tracking
• Portfolio and position management

WHO USES THIS:
-------------
• Limitless traders
• Automated trading systems
• Market researchers
• Multi-exchange arbitrage traders

HOW TO USE:
----------
Called from main CLI with --exchange limitless
./poly --exchange limitless markets --search "bitcoin"
./poly --exchange limitless get-price --market-slug [SLUG]
./poly --exchange limitless place-order --market-slug [SLUG] --price 0.55 --amount 10 (legacy) --side BUY
===============================================================================
"""

import sys
import argparse
import time
from pathlib import Path

# Add shared modules to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "shared"))

# Import shared utilities
from utils import resolve_market_slug_alias

# Import Limitless modules (relative imports)
from .get_markets import LimitlessMarketsAPI
from .limitless_order_placer import LimitlessOrderPlacer


class LimitlessCLI:
    """Limitless Exchange CLI implementation."""
    
    def __init__(self):
        self.markets_api = LimitlessMarketsAPI()
        self.order_placer = None  # Lazy initialization (requires authentication)
    
    def _ensure_authenticated(self):
        """Ensure order placer is initialized and authenticated."""
        if self.order_placer is None:
            try:
                self.order_placer = LimitlessOrderPlacer()
                self.order_placer.authenticate()
            except Exception as e:
                print(f"❌ Authentication failed: {e}")
                print("Please check your LIMITLESS_PRIVATE_KEY in .env file")
                sys.exit(1)
    
    def run(self, args=None):
        """Run the Limitless CLI with given arguments."""
        parser = self.create_parser()
        parsed_args = parser.parse_args(args)
        
        # Execute the appropriate command
        if hasattr(parsed_args, 'func'):
            parsed_args.func(parsed_args)
        else:
            parser.print_help()
    
    def create_parser(self):
        """Create the argument parser for Limitless commands."""
        parser = argparse.ArgumentParser(
            prog="poly --exchange limitless",
            description="Limitless Exchange Trading Commands"
        )
        
        subparsers = parser.add_subparsers(dest='command', help='Available commands')
        
        # Markets command
        markets_parser = subparsers.add_parser('markets', help='Search and browse markets')
        markets_parser.add_argument('--search', required=True, help='Search term for markets')
        markets_parser.add_argument('--limit', type=int, default=10, help='Number of results (default: 10)')
        markets_parser.add_argument('--show-details', action='store_true', help='Show detailed information')
        markets_parser.set_defaults(func=self.cmd_markets)
        
        # Active markets command
        active_parser = subparsers.add_parser('active', help='Browse active markets')
        active_parser.add_argument('--limit', type=int, default=10, help='Number of results (default: 10)')
        active_parser.add_argument('--sort', default='newest', help='Sort by (newest, volume, liquidity)')
        active_parser.add_argument('--category', type=int, help='Filter by category ID')
        active_parser.set_defaults(func=self.cmd_active)
        
        # Get market command
        get_market_parser = subparsers.add_parser('get-market', help='Get specific market details')
        get_market_parser.add_argument('--market-slug', required=True, help='Market slug')
        get_market_parser.add_argument('--show-orderbook', action='store_true', help='Show order book')
        get_market_parser.set_defaults(func=self.cmd_get_market)
        
        # Get price command
        price_parser = subparsers.add_parser('get-price', help='Get current price')
        price_parser.add_argument('--market-slug', required=True, help='Market slug')
        price_parser.add_argument('--show-orderbook', action='store_true', help='Show order book')
        price_parser.set_defaults(func=self.cmd_get_price)
        
        # Place limit order command
        limit_parser = subparsers.add_parser('place-limit', help='Place limit order')
        limit_parser.add_argument('--market-slug', required=True, help='Market slug')
        limit_parser.add_argument('--price', type=float, required=True, help='Limit price (0.01-0.99)')
        limit_parser.add_argument('--shares', type=float, required=True, help='Number of shares to trade')
        limit_parser.add_argument('--side', choices=['BUY', 'SELL'], required=True, help='Order side')
        limit_parser.add_argument('--share-type', choices=['YES', 'NO'], required=True, help='Share type to trade (YES or NO)')
        limit_parser.add_argument('--type', default='GTC', choices=['GTC', 'FOK'], help='Order type (default: GTC)')
        limit_parser.set_defaults(func=self.cmd_place_limit)
        
        # Place market order command
        market_parser = subparsers.add_parser('place-market', help='Place market order (executes immediately)')
        market_parser.add_argument('--market-slug', required=True, help='Market slug')
        market_parser.add_argument('--usdc', type=float, help='USDC amount to spend (for BUY orders only)')
        market_parser.add_argument('--shares', type=float, help='Number of shares to sell (for SELL orders only)')
        market_parser.add_argument('--side', choices=['BUY', 'SELL'], required=True, help='Order side')
        market_parser.add_argument('--share-type', choices=['YES', 'NO'], required=True, help='Share type to trade (YES or NO)')
        market_parser.set_defaults(func=self.cmd_place_market)
        
        # Place order command (legacy - for backwards compatibility)
        order_parser = subparsers.add_parser('place-order', help='Place order (legacy - use place-limit instead)')
        order_parser.add_argument('--market-slug', required=True, help='Market slug')
        order_parser.add_argument('--price', type=float, required=True, help='Order price (0.01-0.99)')
        order_parser.add_argument('--amount', type=float, required=True, help='For BUY: USDC to spend. For SELL: Number of tokens to sell')
        order_parser.add_argument('--side', choices=['BUY', 'SELL'], required=True, help='Order side')
        order_parser.add_argument('--share-type', choices=['YES', 'NO'], required=True, help='Share type to trade (YES or NO)')
        order_parser.add_argument('--type', default='GTC', choices=['GTC', 'FOK'], help='Order type (default: GTC)')
        order_parser.set_defaults(func=self.cmd_place_order)
        
        # Orders command
        orders_parser = subparsers.add_parser('orders', help='View your orders')
        orders_parser.add_argument('--market-slug', required=True, help='Market slug')
        orders_parser.set_defaults(func=self.cmd_orders)
        
        # Cancel order
        cancel_parser = subparsers.add_parser('cancel', help='Cancel order')
        cancel_parser.add_argument('--order-id', required=True, help='Order ID to cancel')
        cancel_parser.set_defaults(func=self.cmd_cancel)
        
        # Cancel all orders
        cancel_all_parser = subparsers.add_parser('cancel-all', help='Cancel all orders in a market')
        cancel_all_parser.add_argument('--market-slug', required=True, help='Market slug')
        cancel_all_parser.set_defaults(func=self.cmd_cancel_all)
        
        # Positions command
        positions_parser = subparsers.add_parser('positions', help='View your positions')
        positions_parser.set_defaults(func=self.cmd_positions)
        
        # BTC Hourly market command
        btc_hourly_parser = subparsers.add_parser('btc-hourly', help='Get current BTC hourly market details')
        btc_hourly_parser.add_argument('--tokens-only', action='store_true', help='Show only token IDs')
        btc_hourly_parser.add_argument('--show-prices', action='store_true', help='Include current market prices')
        btc_hourly_parser.set_defaults(func=self.cmd_btc_hourly)
        
        # Trades command
        trades_parser = subparsers.add_parser('trades', help='View your trade history')
        trades_parser.set_defaults(func=self.cmd_trades)
        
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
            title = market.get('title', 'N/A')
            volume = market.get('volumeFormatted', market.get('volume', '0'))
            liquidity = market.get('liquidityFormatted', market.get('liquidity', '0'))
            
            print(f"{i}. {title}")
            print(f"   Vol: ${volume} | Liq: ${liquidity}")
            print(f"   Slug: {market.get('slug', 'N/A')}")
            
            if args.show_details:
                prices = market.get('prices', [])
                if prices and len(prices) >= 2:
                    print(f"   Prices: YES {prices[0]}% | NO {prices[1]}%")
                status = market.get('status', 'N/A')
                print(f"   Status: {status}")
            
            print()
    
    def cmd_active(self, args):
        """Handle active markets command."""
        result = self.markets_api.get_active_markets(
            limit=args.limit,
            sort_by=args.sort,
            category_id=args.category
        )
        
        markets = result.get('data', [])
        total = result.get('totalMarketsCount', 0)
        
        if not markets:
            print("❌ No active markets found")
            return
        
        print(f"📊 Active Markets (showing {len(markets)} of {total}):")
        print("=" * 70)
        
        for i, market in enumerate(markets, 1):
            title = market.get('title', 'N/A')
            if len(title) > 60:
                title = title[:57] + "..."
            
            volume = market.get('volumeFormatted', '0')
            prices = market.get('prices', [])
            price_str = f"Y:{prices[0]}% N:{prices[1]}%" if len(prices) >= 2 else "N/A"
            
            print(f"{i}. {title}")
            print(f"   Vol: ${volume} | Prices: {price_str}")
            print(f"   Slug: {market.get('slug', 'N/A')}")
            print()
    
    def cmd_get_market(self, args):
        """Handle get-market command."""
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        market = self.markets_api.get_market_by_slug(market_slug)
        
        if not market:
            print(f"❌ Market '{market_slug}' not found")
            return
        
        print(f"📊 Market Details:")
        print(f"Title: {market.get('title', 'N/A')}")
        print(f"Slug: {market.get('slug', 'N/A')}")
        print(f"Status: {market.get('status', 'N/A')}")
        
        deadline = market.get('deadline') or market.get('expirationDate')
        if deadline:
            print(f"Deadline: {deadline}")
        
        volume = market.get('volumeFormatted', market.get('volume', '0'))
        liquidity = market.get('liquidityFormatted', market.get('liquidity', '0'))
        print(f"Volume: ${volume}")
        print(f"Liquidity: ${liquidity}")
        
        prices = market.get('prices', [])
        if prices and len(prices) >= 2:
            print(f"\n💰 Current Prices:")
            print(f"  YES: {prices[0]}%")
            print(f"  NO: {prices[1]}%")
        
        if args.show_orderbook:
            self._show_orderbook(market_slug)
    
    def cmd_get_price(self, args):
        """Handle get-price command."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        buy_price = self.order_placer.get_price(market_slug, side="BUY")
        sell_price = self.order_placer.get_price(market_slug, side="SELL")
        
        if buy_price is None or sell_price is None:
            print(f"❌ Could not get price for market '{market_slug}'")
            return
        
        print(f"💰 Current Prices for '{market_slug}':")
        print(f"  Buy (Ask):  ${buy_price:.4f} ({buy_price*100:.2f}%)")
        print(f"  Sell (Bid): ${sell_price:.4f} ({sell_price*100:.2f}%)")
        
        spread = buy_price - sell_price
        print(f"  Spread:     ${spread:.4f} ({spread*100:.2f}%)")
        
        if args.show_orderbook:
            self._show_orderbook(market_slug)
    
    def _show_orderbook(self, market_slug: str):
        """Display orderbook for a market."""
        self._ensure_authenticated()
        
        orderbook = self.order_placer.get_orderbook(market_slug)
        if not orderbook:
            print("⚠️  Could not fetch orderbook")
            return
        
        print("\n📊 Order Book:")
        
        bids = orderbook.get('bids', [])[:5]
        asks = orderbook.get('asks', [])[:5]
        
        if asks:
            print("  🟢 Asks (Sell Orders):")
            for i, ask in enumerate(asks, 1):
                price = ask.get('price', 0)
                size = ask.get('size', 0)
                print(f"    {i}. ${price:.4f} x {size:.2f}")
        else:
            print("  🟢 No asks available")
        
        if bids:
            print("  🔴 Bids (Buy Orders):")
            for i, bid in enumerate(bids, 1):
                price = bid.get('price', 0)
                size = bid.get('size', 0)
                print(f"    {i}. ${price:.4f} x {size:.2f}")
        else:
            print("  🔴 No bids available")
    
    def cmd_place_limit(self, args):
        """Handle place-limit command."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        try:
            # Get market details for confirmation (now authenticated)
            market = self.order_placer._get_market(market_slug)
            if not market:
                print(f"❌ Market '{market_slug}' not found")
                return
            
            # Get trading details for confirmation
            token_id, verifying_contract = self.order_placer._get_trading_details(market, args.side, args.share_type)
            
            # Show order confirmation
            print(f"\n📋 ORDER CONFIRMATION")
            print("=" * 60)
            print(f"📊 Market: {market.get('title', 'N/A')}")
            print(f"🔗 Slug: {market_slug}")
            print(f"📈 Share Type: {args.share_type}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Price: ${args.price:.4f}")
            print(f"💵 Amount: {args.shares} shares @ ${args.price:.4f} = ${args.shares * args.price:.2f} USDC")
            print(f"🎯 Type: {args.type}")
            print(f"⏰ Expiration: 30 days")
            print("")
            print(f"🔧 Technical Details:")
            print(f"  📍 Token ID: {token_id}")
            print(f"  👤 Maker: {self.order_placer.account.address}")
            print(f"  🏭 Contract: {verifying_contract}")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.share_type} {args.side.upper()} limit order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing order...")
            
            result = self.order_placer.place_limit_order(
                market_slug=market_slug,
                price=args.price,
                amount=args.shares,
                side=args.side,
                share_type=args.share_type
            )
            
            print(f"✅ Limit order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Share Type: {args.share_type}")
            print(f"Side: {args.side}")
            print(f"Price: ${args.price:.4f}")
            print(f"Shares: {args.shares}")
            print(f"Value: ${args.shares * args.price:.2f} USDC")
            print(f"Type: {args.type}")
            
        except Exception as e:
            print(f"❌ Failed to place limit order: {e}")
    
    def cmd_place_market(self, args):
        """Handle place-market command."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        try:
            # Get market details for confirmation
            market = self.order_placer._get_market(market_slug)
            if not market:
                print(f"❌ Market '{market_slug}' not found")
                return
            
            # Get current market price
            
            # Get trading details for confirmation
            token_id, verifying_contract = self.order_placer._get_trading_details(market, args.side, args.share_type)
            
            # Calculate order parameters for display
            if args.side.upper() == "BUY":
                usdc_amount = args.usdc
                display_amount = f"${usdc_amount:.2f} USDC"
            else:  # SELL
                shares_amount = args.shares
                display_amount = f"{shares_amount} shares"
            
            # Show order confirmation
            print(f"\n📋 MARKET ORDER CONFIRMATION")
            print("=" * 60)
            print(f"📊 Market: {market.get('title', 'N/A')}")
            print(f"🔗 Slug: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Market Price: ${market_price:.4f}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: MARKET (FOK - immediate execution)")
            print(f"⏰ Expiration: Immediate")
            print("")
            print(f"🔧 Technical Details:")
            print(f"  📍 Token ID: {token_id}")
            print(f"  👤 Maker: {self.order_placer.account.address}")
            print(f"  📊 Maker Amount: {maker_amount:,}")
            print(f"  💸 Taker Amount: {taker_amount:,}")
            print(f"  🏭 Contract: {verifying_contract}")
            print("")
            print(f"🔐 Full Order Parameters:")
            print(f"  \"salt\": {int(time.time() * 1000000)},")
            print(f"  \"maker\": \"{self.order_placer.account.address}\",")
            print(f"  \"signer\": \"{self.order_placer.account.address}\",")
            print(f"  \"taker\": \"0x0000000000000000000000000000000000000000\",")
            print(f"  \"tokenId\": \"{token_id}\",")
            print(f"  \"makerAmount\": {maker_amount},")
            print(f"  \"takerAmount\": {taker_amount},")
            print(f"  \"expiration\": {int(time.time()) + 300},  # 5 minutes for FOK")
            print(f"  \"nonce\": 0,")
            print(f"  \"feeRateBps\": 0,")
            print(f"  \"side\": {0 if args.side.upper() == "BUY" else 1},")
            print(f"  \"signatureType\": 2  # EOA signature")
            print("")
            print(f"⚠️  Market orders execute immediately at best available price")
            print(f"⚠️  Price may differ from current market price due to slippage")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.share_type} {args.side.upper()} market order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing market order at ${market_price:.4f}...")
            
            result = self.order_placer.place_market_order(
                market_slug=market_slug,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                share_type=args.share_type
            )
            
            print(f"✅ Market order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Share Type: {args.share_type}")
            print(f"Side: {args.side}")
            print(f"Amount: {display_amount}")
            return
            
        except Exception as e:
            print(f"⚠️  Could not fetch market details: {e}")
            print(f"📊 Market: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: MARKET (FOK - immediate execution)")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.share_type} {args.side.upper()} market order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing market order...")
            
            result = self.order_placer.place_market_order(
                market_slug=market_slug,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                share_type=args.share_type
            )
            
            print(f"✅ Market order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Share Type: {args.share_type}")
            print(f"Side: {args.side}")
            print(f"Amount: {display_amount}")
            return
            
            # Calculate order parameters for display
            scaled_amount = int(args.usdc * 1e18)  # USDC has 6 decimals
            
            if args.side.upper() == "BUY":
                maker_amount = scaled_amount
                taker_amount = int(scaled_amount / market_price)
            else:  # SELL
                maker_amount = scaled_amount
                taker_amount = int(scaled_amount * market_price)
            
            # Show order confirmation
            print(f"\n📋 MARKET ORDER CONFIRMATION")
            print("=" * 60)
            print(f"📊 Market: {market.get('title', 'N/A')}")
            print(f"🔗 Slug: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Market Price: ${market_price:.4f}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: MARKET (FOK - immediate execution)")
            print(f"⏰ Expiration: Immediate")
            print("")
            print(f"🔧 Technical Details:")
            print(f"  📍 Token ID: {token_id}")
            print(f"  👤 Maker: {self.order_placer.account.address}")
            print(f"  📊 Maker Amount: {maker_amount:,}")
            print(f"  💸 Taker Amount: {taker_amount:,}")
            print(f"  🏭 Contract: {verifying_contract}")
            print("")
            print(f"🔐 Full Order Parameters:")
            print(f"  \"salt\": {int(time.time() * 1000000)},")
            print(f"  \"maker\": \"{self.order_placer.account.address}\",")
            print(f"  \"signer\": \"{self.order_placer.account.address}\",")
            print(f"  \"taker\": \"0x0000000000000000000000000000000000000000\",")
            print(f"  \"tokenId\": \"{token_id}\",")
            print(f"  \"makerAmount\": {maker_amount},")
            print(f"  \"takerAmount\": {taker_amount},")
            print(f"  \"expiration\": {int(time.time()) + 300},  # 5 minutes for FOK")
            print(f"  \"nonce\": 0,")
            print(f"  \"feeRateBps\": 0,")
            print(f"  \"side\": {0 if args.side.upper() == "BUY" else 1},")
            print(f"  \"signatureType\": 2  # EOA signature")
            print("")
            print(f"⚠️  Market orders execute immediately at best available price")
            print(f"⚠️  Price may differ from current market price due to slippage")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.share_type} {args.side.upper()} market order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing market order at ${market_price:.4f}...")
            
            result = self.order_placer.place_market_order(
                market_slug=market_slug,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                share_type=args.share_type
            )
            
            print(f"✅ Market order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Share Type: {args.share_type}")
            print(f"Side: {args.side}")
            print(f"Amount: {display_amount}")
            print(f"Executed at: ${market_price:.4f}")
            
        except Exception as e:
            print(f"❌ Failed to place market order: {e}")
    
    def cmd_place_order(self, args):
        """Handle place-order command (legacy)."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        try:
            # Get market details for confirmation
            market = self.order_placer._get_market(market_slug)
            if not market:
                print(f"❌ Market '{market_slug}' not found")
                return
            
            # Get trading details for confirmation
            token_id, verifying_contract = self.order_placer._get_trading_details(market, args.side, args.share_type)
            
            # Calculate order parameters for display
            scaled_amount = int(args.usdc * 1e18)  # USDC has 6 decimals
            
            if args.side.upper() == "BUY":
                maker_amount = scaled_amount  # USDC to spend
                taker_amount = 1  # Infinite slippage
            else:  # SELL
                maker_amount = scaled_amount  # Tokens to sell
                taker_amount = 1  # Infinite slippage
            
            # Show order confirmation
            print(f"\n📋 ORDER CONFIRMATION (Legacy Command)")
            print("=" * 60)
            print(f"📊 Market: {market.get('title', 'N/A')}")
            print(f"🔗 Slug: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Price: ${args.price:.4f}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: {args.type}")
            print(f"⏰ Expiration: 30 days")
            print("")
            print(f"🔧 Technical Details:")
            print(f"  📍 Token ID: {token_id}")
            print(f"  👤 Maker: {self.order_placer.account.address}")
            print(f"  📊 Maker Amount: {maker_amount:,}")
            print(f"  💸 Taker Amount: {taker_amount:,}")
            print(f"  🏭 Contract: {verifying_contract}")
            print("")
            print(f"🔐 Full Order Parameters:")
            print(f"  \"salt\": {int(time.time() * 1000000)},")
            print(f"  \"maker\": \"{self.order_placer.account.address}\",")
            print(f"  \"signer\": \"{self.order_placer.account.address}\",")
            print(f"  \"taker\": \"0x0000000000000000000000000000000000000000\",")
            print(f"  \"tokenId\": \"{token_id}\",")
            print(f"  \"makerAmount\": {maker_amount},")
            print(f"  \"takerAmount\": {taker_amount},")
            print(f"  \"expiration\": {int(time.time()) + (30 * 24 * 60 * 60)},")
            print(f"  \"nonce\": 0,")
            print(f"  \"price\": {args.price},  # Required for GTC orders (0.01-0.99)")
            print(f"  \"feeRateBps\": 0,")
            print(f"  \"side\": {0 if args.side.upper() == "BUY" else 1},")
            print(f"  \"signatureType\": 2  # EOA signature")
            print("")
            print(f"💡 Consider using 'place-limit' or 'place-market' commands instead")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.side.upper()} order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing order...")
            
            result = self.order_placer.place_order(
                market_slug=market_slug,
                price=args.price,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                order_type=args.type
            )
            
            print(f"✅ Order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Side: {args.side}")
            print(f"Price: ${args.price:.4f}")
            print(f"Amount: {display_amount}")
            print(f"Type: {args.type}")
            return
            
        except Exception as e:
            print(f"⚠️  Could not fetch market details: {e}")
            print(f"📊 Market: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Price: ${args.price:.4f}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: {args.type}")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.side.upper()} order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing order...")
            
            result = self.order_placer.place_order(
                market_slug=market_slug,
                price=args.price,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                order_type=args.type
            )
            
            print(f"✅ Order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Side: {args.side}")
            print(f"Price: ${args.price:.4f}")
            print(f"Amount: {display_amount}")
            print(f"Type: {args.type}")
            return
            
            # Calculate order parameters for display
            scaled_amount = int(args.usdc * 1e18)  # USDC has 6 decimals
            
            if args.side.upper() == "BUY":
                maker_amount = scaled_amount  # USDC to spend
                taker_amount = 1  # Infinite slippage
            else:  # SELL
                maker_amount = scaled_amount  # Tokens to sell
                taker_amount = 1  # Infinite slippage
            
            # Show order confirmation
            print(f"\n📋 ORDER CONFIRMATION (Legacy Command)")
            print("=" * 60)
            print(f"📊 Market: {market.get('title', 'N/A')}")
            print(f"🔗 Slug: {market_slug}")
            print(f"📈 Side: {args.side}")
            print(f"💰 Price: ${args.price:.4f}")
            print(f"💵 Amount: {display_amount}")
            print(f"🎯 Type: {args.type}")
            print(f"⏰ Expiration: 30 days")
            print("")
            print(f"🔧 Technical Details:")
            print(f"  📍 Token ID: {token_id}")
            print(f"  👤 Maker: {self.order_placer.account.address}")
            print(f"  📊 Maker Amount: {maker_amount:,}")
            print(f"  💸 Taker Amount: {taker_amount:,}")
            print(f"  🏭 Contract: {verifying_contract}")
            print("")
            print(f"🔐 Full Order Parameters:")
            print(f"  \"salt\": {int(time.time() * 1000000)},")
            print(f"  \"maker\": \"{self.order_placer.account.address}\",")
            print(f"  \"signer\": \"{self.order_placer.account.address}\",")
            print(f"  \"taker\": \"0x0000000000000000000000000000000000000000\",")
            print(f"  \"tokenId\": \"{token_id}\",")
            print(f"  \"makerAmount\": {maker_amount},")
            print(f"  \"takerAmount\": {taker_amount},")
            print(f"  \"expiration\": {int(time.time()) + (30 * 24 * 60 * 60)},")
            print(f"  \"nonce\": 0,")
            print(f"  \"price\": {args.price},  # Required for GTC orders (0.01-0.99)")
            print(f"  \"feeRateBps\": 0,")
            print(f"  \"side\": {0 if args.side.upper() == "BUY" else 1},")
            print(f"  \"signatureType\": 2  # EOA signature")
            print("")
            print(f"💡 Consider using 'place-limit' or 'place-market' commands instead")
            print("=" * 60)
            
            # Ask for confirmation
            confirm = input(f"\n🤔 Place this {args.side.upper()} order? (y/N): ").strip().lower()
            if confirm not in ['y', 'yes']:
                print("❌ Order cancelled by user")
                return
            
            print(f"\n⏳ Placing order...")
            
            result = self.order_placer.place_order(
                market_slug=market_slug,
                price=args.price,
                usdc_amount=args.usdc, shares_amount=args.shares,
                side=args.side,
                order_type=args.type
            )
            
            print(f"✅ Order placed successfully!")
            print(f"Market: {market_slug}")
            print(f"Side: {args.side}")
            print(f"Price: ${args.price:.4f}")
            print(f"Amount: {display_amount}")
            print(f"Type: {args.type}")
            
        except Exception as e:
            print(f"❌ Failed to place order: {e}")
    
    def cmd_orders(self, args):
        """Handle orders command."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        try:
            orders = self.order_placer.get_user_orders(market_slug)
            
            if not orders:
                print(f"📋 No orders found for '{market_slug}'")
                return
            
            print(f"📋 Your Orders for '{market_slug}':")
            print("=" * 50)
            
            for order in orders:
                print(f"ID: {order.get('id', 'N/A')}")
                print(f"Side: {order.get('side', 'N/A')}")
                print(f"Price: ${order.get('price', 0):.4f}")
                print(f"Quantity: {order.get('quantity', 0)}")
                print(f"Status: {order.get('status', 'N/A')}")
                print()
                
        except Exception as e:
            print(f"❌ Failed to get orders: {e}")
    
    def cmd_cancel(self, args):
        """Handle cancel command."""
        self._ensure_authenticated()
        
        try:
            self.order_placer.cancel_order(args.order_id)
            print(f"✅ Order {args.order_id} cancelled successfully!")
        except Exception as e:
            print(f"❌ Failed to cancel order: {e}")
    
    def cmd_cancel_all(self, args):
        """Handle cancel-all command."""
        self._ensure_authenticated()
        
        # Resolve market slug alias if necessary
        market_slug = resolve_market_slug_alias(args.market_slug)
        
        try:
            self.order_placer.cancel_all_orders(market_slug)
            print(f"✅ All orders cancelled for '{market_slug}'")
        except Exception as e:
            print(f"❌ Failed to cancel orders: {e}")
    
    def cmd_positions(self, args):
        """Handle positions command."""
        self._ensure_authenticated()
        
        try:
            positions = self.order_placer.get_positions()
            
            clob_positions = positions.get('clob', [])
            amm_positions = positions.get('amm', [])
            
            if not clob_positions and not amm_positions:
                print("📋 No positions found")
                return
            
            print("📋 Your Positions:")
            print("=" * 50)
            
            if clob_positions:
                print("\n🔷 CLOB Positions:")
                for pos in clob_positions:
                    market = pos.get('market', {})
                    print(f"  Market: {market.get('title', 'N/A')}")
                    
                    positions_data = pos.get('positions', {})
                    yes_pos = positions_data.get('yes', {})
                    no_pos = positions_data.get('no', {})
                    
                    if yes_pos:
                        print(f"    YES - Cost: ${yes_pos.get('cost', 0)} | "
                              f"Value: ${yes_pos.get('marketValue', 0)} | "
                              f"P&L: ${yes_pos.get('unrealizedPnl', 0)}")
                    if no_pos:
                        print(f"    NO  - Cost: ${no_pos.get('cost', 0)} | "
                              f"Value: ${no_pos.get('marketValue', 0)} | "
                              f"P&L: ${no_pos.get('unrealizedPnl', 0)}")
                    print()
            
            if amm_positions:
                print("\n🔶 AMM Positions:")
                for pos in amm_positions:
                    market = pos.get('market', {})
                    print(f"  Market: {market.get('title', 'N/A')}")
                    print(f"  Collateral: ${pos.get('collateralAmount', 0)}")
                    print(f"  Tokens: {pos.get('outcomeTokenAmount', 0)}")
                    print()
                    
        except Exception as e:
            print(f"❌ Failed to get positions: {e}")
    
    def cmd_trades(self, args):
        """Handle trades command."""
        self._ensure_authenticated()
        
        try:
            trades = self.order_placer.get_trades()
            
            if not trades:
                print("📋 No trades found")
                return
            
            print(f"📋 Your Trade History ({len(trades)} trades):")
            print("=" * 50)
            
            for trade in trades[:20]:  # Show last 20 trades
                print(f"Market: {trade.get('market', 'N/A')}")
                print(f"Side: {trade.get('side', 'N/A')}")
                print(f"Price: ${trade.get('price', 0):.4f}")
                print(f"Amount: {trade.get('amount', 0)}")
                print(f"Time: {trade.get('timestamp', 'N/A')}")
                print()
                
        except Exception as e:
            print(f"❌ Failed to get trades: {e}")
    
    def cmd_btc_hourly(self, args):
        """Handle btc-hourly command."""
        print("🔍 Finding current BTC hourly 'Up or Down' market on Limitless with full details...")
        
        # Import the print function from get_markets
        from .get_markets import print_btc_hourly_market_details, get_hourly_btc_market_details
        
        try:
            details = get_hourly_btc_market_details()
            
            if not details:
                print("❌ No active BTC hourly market found!")
                print("This could mean:")
                print("  - No BTC hourly markets are currently active")
                print("  - All current hourly markets have expired")
                print("  - Market format has changed")
                print("  - API connectivity issues")
                return
            
            if args.tokens_only:
                # Show only token IDs
                print("\n🎯 Token IDs Only:")
                print(f"YES/UP Token:   {details.get('yes_token_id', 'N/A')}")
                print(f"NO/DOWN Token:  {details.get('no_token_id', 'N/A')}")
                return
            
            # Print full details
            print_btc_hourly_market_details(details)
            
            # Show additional price information if requested
            if args.show_prices:
                prices = details.get('prices', [])
                if prices and len(prices) >= 2:
                    print(f"\n💰 Live Market Prices:")
                    print(f"  YES/UP:   {prices[0]}%")
                    print(f"  NO/DOWN:  {prices[1]}%")
                    
                    # Calculate spread
                    try:
                        yes_price = float(prices[0]) / 100
                        no_price = float(prices[1]) / 100
                        spread = abs(yes_price - no_price)
                        print(f"  Spread:   {spread*100:.1f}%")
                    except:
                        print(f"  Spread:   Could not calculate")
                else:
                    print(f"\n⚠️  Could not fetch live prices")
        
        except Exception as e:
            print(f"❌ Error fetching BTC hourly market details: {e}")
