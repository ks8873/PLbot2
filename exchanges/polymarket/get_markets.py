"""
===============================================================================
POLYMARKET MARKET DISCOVERY ENGINE
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file finds and retrieves information about markets on Polymarket.
It's your market discovery toolkit that:
• Searches for markets by keywords (bitcoin, election, sports, etc.)
• Gets detailed market information (questions, prices, volume)
• Retrieves token IDs needed for trading
• Finds the current BTC hourly "Up or Down" market automatically
• Provides market data in a clean, usable format

WHO USES THIS:
-------------
• Traders looking for specific markets to trade
• Automated systems that need to find markets programmatically
• Market researchers analyzing Polymarket data
• The CLI system uses this to power market search commands

HOW TO USE:
----------
api = PolymarketMarketsAPI()
markets = api.search_markets("bitcoin")          # Find Bitcoin markets
market = api.get_market_by_slug("market-slug")   # Get specific market
btc_market = api.find_current_btc_hourly_market() # Get current hourly BTC

EXAMPLE:
-------
To find and get the current BTC hourly market:
1. Create API instance: api = PolymarketMarketsAPI()
2. Find market: market = api.find_current_btc_hourly_market()
3. Get tokens: tokens = market.get('clobTokenIds')
4. Use tokens for trading with the order placer
===============================================================================
"""

import requests
import json
import re
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timezone
from shared.utils import (
    generate_btc_hourly_slug,
    parse_end_date,
    is_market_active,
    format_time_remaining,
    validate_token_id,
    extract_tokens_from_market,
    is_bitcoin_hourly_market
)


class PolymarketMarketsAPI:
    """
    Helper class to interact with Polymarket's Gamma Markets API.
    """
    
    BASE_URL = "https://gamma-api.polymarket.com"
    
    def __init__(self):
        self.session = requests.Session()
    
    def get_markets(
        self,
        limit: int = 100,
        offset: int = 0,
        closed: bool = False,
        active: bool = True,
        order: str = "volume24hr",
        ascending: bool = False
    ) -> List[Dict]:
        """
        Get markets from Polymarket.
        
        Args:
            limit: Number of markets to return (max 100)
            offset: Offset for pagination
            closed: Include closed markets
            active: Include active markets
            order: Sort order (volume24hr, liquidity, etc.)
            ascending: Sort ascending or descending
            
        Returns:
            List of market data
        """
        url = f"{self.BASE_URL}/markets"
        params = {
            "limit": limit,
            "offset": offset,
            "closed": str(closed).lower(),
            "active": str(active).lower(),
            "order": order,
            "ascending": str(ascending).lower()
        }
        
        response = self.session.get(url, params=params)
        response.raise_for_status()
        return response.json()
    
    def search_markets(self, query: str, limit: int = 20) -> List[Dict]:
        """
        Search for markets by keyword.
        
        Args:
            query: Search query string
            limit: Number of results to return
            
        Returns:
            List of matching markets
        """
        markets = self.get_markets(limit=100)
        
        # Filter markets by search query
        results = []
        query_lower = query.lower()
        
        for market in markets:
            question = market.get("question", "").lower()
            description = market.get("description", "").lower()
            
            if query_lower in question or query_lower in description:
                results.append(market)
                if len(results) >= limit:
                    break
        
        return results
    
    def get_market_by_id(self, market_id: str) -> Optional[Dict]:
        """
        Get market details by ID.
        
        Args:
            market_id: The market ID
            
        Returns:
            Market data dictionary or None if not found
        """
        try:
            url = f"{self.BASE_URL}/markets/{market_id}"
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception:
            return None

    def get_market_by_slug(self, slug: str) -> Optional[Dict]:
        """
        Get a specific market by its slug.
        
        Args:
            slug: Market slug (URL-friendly identifier)
            
        Returns:
            Market data or None if not found
        """
        # Try the correct slug endpoint first
        url = f"{self.BASE_URL}/markets/slug/{slug}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            data = response.json()
            
            # Check if we got a market directly
            if data.get('id'):
                return data
            # If we got an event with markets array, return first market
            elif isinstance(data.get('markets'), list) and data['markets']:
                return data['markets'][0]
        except Exception:
            pass
        
        # Fallback to events endpoint
        try:
            url = f"{self.BASE_URL}/events/slug/{slug}"
            response = self.session.get(url)
            response.raise_for_status()
            data = response.json()
            
            # If we got an event with markets array, return first market
            if isinstance(data.get('markets'), list) and data['markets']:
                return data['markets'][0]
        except Exception:
            pass
        
        return None
    
    def get_market_trades(self, condition_id: str, limit: int = 100) -> List[Dict]:
        """
        Get recent trades for a market.
        
        Args:
            condition_id: Market condition ID
            limit: Number of trades to return
            
        Returns:
            List of recent trades
        """
        url = f"{self.BASE_URL}/trades"
        params = {
            "condition_id": condition_id,
            "limit": limit
        }
        
        response = self.session.get(url, params=params)
        response.raise_for_status()
        return response.json()
    
    def _generate_btc_hourly_slug(self, now: Optional[datetime] = None) -> str:
        """Generate Polymarket slug for current hour in ET timezone."""
        return generate_btc_hourly_slug(now)
    
    def find_current_btc_hourly_market(self) -> Optional[Dict]:
        """
        Find the current active hourly BTC Up or Down market on Polymarket.
        Uses the CLOB API endpoint (same as Order_placer.py) for consistency.
        
        Returns:
            Market data with token IDs for the current hourly BTC market or None if not found
        """
        try:
            # Use CLOB API endpoint like Order_placer.py does
            clob_url = "https://clob.polymarket.com/markets"
            headers = {"User-Agent": "PolymarketTerminal/1.0"}
            
            resp = requests.get(clob_url, headers=headers, timeout=15)
            if resp.status_code != 200:
                # Fallback to Gamma API with search
                markets = self.search_markets("bitcoin", limit=100)
                if not markets:
                    return None
            else:
                data = resp.json()
                # CLOB API returns list directly or in "data" field (new structure) or "markets" field (old)
                markets = data if isinstance(data, list) else data.get("data", data.get("markets", []))
                
                # If we got CLOB markets, need to enrich with Gamma data
                # For now, filter through CLOB then get full data from Gamma
                clob_btc_markets = []
                for market in markets:
                    title = (market.get("title") or market.get("question") or "").lower()
                    has_bitcoin = "bitcoin" in title or "btc" in title
                    has_up_down = ("up" in title and "down" in title) or "up or down" in title
                    has_hour = any(x in title for x in ["am", "pm", ":00", "hour", "1h"])
                    
                    if has_bitcoin and has_up_down and has_hour:
                        clob_btc_markets.append(market)
                
                # Get full market details from Gamma API for found markets
                if clob_btc_markets:
                    # Try to find the market in Gamma API for full details
                    gamma_markets = self.search_markets("bitcoin", limit=100)
                    
                    # Match CLOB market IDs with Gamma markets
                    clob_ids = {str(m.get("id")) for m in clob_btc_markets}
                    markets = [m for m in gamma_markets if str(m.get("id")) in clob_ids]
                    
                    if not markets:
                        # If no match, use search results directly
                        markets = self.search_markets("bitcoin", limit=100)
                else:
                    # No CLOB markets found, search Gamma directly
                    markets = self.search_markets("bitcoin", limit=100)
            
            if not markets:
                return None
            
            now = datetime.now(timezone.utc)
            btc_hourly_markets = []
            
            for market in markets:
                # Get title/question
                title = (market.get("title") or market.get("question") or "").lower()
                
                # Check for BTC hourly "up or down" pattern
                if is_bitcoin_hourly_market(title):
                    end_date = market.get("endDate") or market.get("end_date_iso") or market.get("closeTime")
                    market_id = market.get("id")
                    
                    if end_date and market_id:
                        if is_market_active(market, now):
                            btc_hourly_markets.append({
                                "market": market,
                                "end_time": end_time,
                                "id": str(market_id),
                                "title": market.get("title") or market.get("question"),
                                "endDate": end_date
                            })
            
            if btc_hourly_markets:
                # Sort by end time (soonest to expire first - most current market)
                btc_hourly_markets.sort(key=lambda m: m["end_time"])
                return btc_hourly_markets[0]["market"]
            
            # Fallback: Try to fetch by generated slug for current hour
            # This matches Order_placer.py fallback strategy
            print("Trying fallback: fetching by generated slug for current hour...")
            slug = self._generate_btc_hourly_slug()
            print(f"Generated slug: {slug}")
            
            try:
                market = self.get_market_by_slug(slug)
                if market:
                    # Verify it's active
                    if is_market_active(market, now):
                        print(f"✅ Found market via slug: {market.get('question')}")
                        return market
            except Exception as e:
                print(f"Fallback slug fetch failed: {e}")
                    
        except Exception as e:
            print(f"Error finding BTC hourly market: {e}")
            import traceback
            traceback.print_exc()
        
        return None
    
    def get_btc_hourly_market_tokens(self) -> Tuple[Optional[str], Optional[str], Optional[Dict]]:
        """
        Get YES and NO token IDs for the current BTC hourly market.
        
        Returns:
            Tuple of (yes_token_id, no_token_id, market_data) or (None, None, None) if not found
        """
        market = self.find_current_btc_hourly_market()
        if not market:
            return None, None, None
        
        # Try to get token IDs from clobTokenIds field (primary method)
        tokens = extract_tokens_from_market(market)
        if tokens:
            # First token is typically YES, second is NO
            yes_token = str(tokens[0]) if len(tokens) > 0 else None
            no_token = str(tokens[1]) if len(tokens) > 1 else None
            return yes_token, no_token, market
        
        # Fallback: Try to get from tokens array
        tokens = market.get("tokens", [])
        yes_token = None
        no_token = None
        
        for token in tokens:
            outcome = token.get("outcome", "").lower()
            token_id = token.get("token_id")
            if token_id:
                if "yes" in outcome or "up" in outcome:
                    yes_token = token_id
                elif "no" in outcome or "down" in outcome:
                    no_token = token_id
        
        return yes_token, no_token, market

    def get_btc_hourly_market_details(self) -> Optional[Dict]:
        """
        Get comprehensive details for the current BTC hourly market including:
        - Market ID and slug
        - YES/NO token IDs  
        - Strike price (effective BTC price at hour start)
        - Time remaining until resolution
        - Orderbook data for both tokens
        
        Returns:
            Dictionary with all market details or None if not found
        """
        market = self.find_current_btc_hourly_market()
        if not market:
            return None
        
        # Get token IDs
        yes_token, no_token, _ = self.get_btc_hourly_market_tokens()
        
        # Get end date from multiple possible fields
        end_date = (market.get('end_date_iso') or 
                   market.get('endDate') or 
                   market.get('end_time'))
        
        # Calculate effective strike price (BTC price at hour start)
        strike_price = None
        if end_date:
            strike_price = self._get_effective_polymarket_strike(end_date)
        
        # Fallback to title extraction if effective strike fails
        if not strike_price:
            strike_price = self._extract_polymarket_strike(market.get('question', ''))
        
        # Calculate time remaining
        time_remaining = self._calculate_time_remaining(end_date)
        
        # Get orderbook data
        orderbook_data = self._get_token_orderbooks(yes_token, no_token)
        
        return {
            'market': market,
            'market_id': market.get('id'),
            'market_slug': market.get('slug'),
            'question': market.get('question'),
            'yes_token_id': yes_token,
            'no_token_id': no_token,
            'strike_price': strike_price,
            'time_remaining': time_remaining,
            'end_date': end_date,
            'orderbook': orderbook_data,
            'volume_24h': market.get('volume24hr', 0),
            'liquidity': market.get('liquidity', 0),
            'active': market.get('active', False)
        }
    
    def _extract_polymarket_strike(self, title: str) -> Optional[float]:
        """Extract strike price from Polymarket title.
        For Polymarket, the effective strike is the BTC price at the start of the hour,
        not a price mentioned in the title.
        """
        # Try to extract from title first (fallback)
        match = re.search(r'\$(\d+[\d,]*(?:\.\d+)?)', title)
        if match:
            return float(match.group(1).replace(',', ''))
        
        # Last number in string
        matches = list(re.finditer(r'(\d+[\d,]*(?:\.\d+)?)', title))
        if matches:
            last_match = matches[-1]
            return float(last_match.group(1).replace(',', ''))
        
        return None
    
    def _get_effective_polymarket_strike(self, end_date_iso: str) -> Optional[float]:
        """Get Polymarket effective strike by fetching BTC price at hour start."""
        try:
            expiry_dt = datetime.fromisoformat(end_date_iso.replace('Z', '+00:00'))
            hour_start_ms = int((expiry_dt.timestamp() - 3600) * 1000)
            
            # Fetch BTC price at hour start from Binance
            return self._fetch_btc_usd_price_at(hour_start_ms)
        except Exception as e:
            print(f"Warning: Could not fetch effective strike: {e}")
            return None
    
    def _fetch_btc_usd_price_at(self, timestamp_ms: int) -> Optional[float]:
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
    
    def _calculate_time_remaining(self, end_date_iso: str) -> Dict:
        """Calculate time remaining until market resolution."""
        if not end_date_iso:
            return {'seconds': 0, 'formatted': 'Unknown', 'expired': True}
        
        try:
            expiry = datetime.fromisoformat(end_date_iso.replace('Z', '+00:00'))
            now = datetime.now(timezone.utc)
            diff = (expiry - now).total_seconds()
            
            if diff <= 0:
                return {'seconds': 0, 'formatted': 'Expired', 'expired': True}
            
            # Format time remaining
            days = int(diff // 86400)
            hours = int((diff % 86400) // 3600)
            minutes = int((diff % 3600) // 60)
            seconds = int(diff % 60)
            
            if days > 0:
                formatted = f"{days}d {hours}h {minutes}m"
            elif hours > 0:
                formatted = f"{hours}h {minutes}m {seconds}s"
            else:
                formatted = f"{minutes}m {seconds}s"
            
            return {
                'seconds': int(diff),
                'formatted': formatted,
                'expired': False
            }
        except Exception as e:
            return {'seconds': 0, 'formatted': f'Error: {e}', 'expired': True}
    
    def _seconds_left(self, end_date_iso: str) -> int:
        """Calculate seconds remaining until expiry (from logger)."""
        try:
            expiry = datetime.fromisoformat(end_date_iso.replace('Z', '+00:00'))
            now = datetime.now(timezone.utc)
            diff = (expiry - now).total_seconds()
            return max(0, int(diff))
        except Exception:
            return 0
    
    def _get_token_orderbooks(self, yes_token: str, no_token: str) -> Dict:
        """Get orderbook data for YES and NO tokens."""
        orderbooks = {'yes': None, 'no': None}
        
        # Note: Polymarket API doesn't have get_orderbook method like Limitless
        # For now, we'll return None and indicate this in the output
        # This could be implemented in the future using Polymarket's CLOB API
        
        if yes_token:
            orderbooks['yes'] = {'note': 'Orderbook not available for Polymarket in current implementation'}
        
        if no_token:
            orderbooks['no'] = {'note': 'Orderbook not available for Polymarket in current implementation'}
        
        return orderbooks


def print_market_details(market: Dict):
    """
    Print detailed information about a market.
    """
    print(f"\n{'='*80}")
    print(f"MARKET: {market.get('question', 'N/A')}")
    print(f"{'='*80}")
    
    print(f"\n📊 Basic Info:")
    print(f"  Slug: {market.get('slug', 'N/A')}")
    print(f"  Market ID: {market.get('id', 'N/A')}")
    print(f"  Condition ID: {market.get('condition_id', 'N/A')}")
    print(f"  Active: {market.get('active', 'N/A')}")
    print(f"  Closed: {market.get('closed', 'N/A')}")
    
    # End date
    end_date = market.get('end_date_iso')
    if end_date:
        try:
            dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            print(f"  End Date: {dt.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        except:
            print(f"  End Date: {end_date}")
    
    # Volume and liquidity
    print(f"\n💰 Trading Info:")
    print(f"  24h Volume: ${float(market.get('volume24hr', 0)):,.2f}")
    print(f"  Total Volume: ${float(market.get('volume', 0)):,.2f}")
    print(f"  Liquidity: ${float(market.get('liquidity', 0)):,.2f}")
    
    # Tokens
    print(f"\n🎯 Tokens:")
    tokens = market.get('tokens', [])
    for token in tokens:
        outcome = token.get('outcome', 'N/A')
        token_id = token.get('token_id', 'N/A')
        price = token.get('price', 0)
        winner = token.get('winner', False)
        
        print(f"\n  {outcome}:")
        print(f"    Token ID: {token_id}")
        print(f"    Price: ${price:.4f} ({price*100:.2f}%)")
        if winner:
            print(f"    Status: ✓ WINNER")
    
    # Description
    description = market.get('description', '')
    if description:
        print(f"\n📝 Description:")
        # Truncate long descriptions
        if len(description) > 200:
            description = description[:200] + "..."
        print(f"  {description}")
    
    # Tags
    tags = market.get('tags', [])
    if tags:
        print(f"\n🏷️  Tags: {', '.join(tags)}")


def print_btc_hourly_market_details(details: Dict):
    """
    Print comprehensive information about the current BTC hourly market.
    
    Args:
        details: Dictionary from get_btc_hourly_market_details()
    """
    print(f"\n{'='*80}")
    print(f"CURRENT BTC HOURLY MARKET DETAILS")
    print(f"{'='*80}")
    
    # Basic market info
    print(f"\n📊 Market Information:")
    print(f"  Question: {details.get('question', 'N/A')}")
    print(f"  Market ID: {details.get('market_id', 'N/A')}")
    print(f"  Market Slug: {details.get('market_slug', 'N/A')}")
    print(f"  Active: {'✅ Yes' if details.get('active') else '❌ No'}")
    
    # Trading info
    print(f"\n💰 Trading Information:")
    print(f"  24h Volume: ${float(details.get('volume_24h', 0)):,.2f}")
    print(f"  Liquidity: ${float(details.get('liquidity', 0)):,.2f}")
    
    # Token IDs
    print(f"\n🎯 Token IDs:")
    print(f"  YES/UP Token:   {details.get('yes_token_id', 'N/A')}")
    print(f"  NO/DOWN Token:  {details.get('no_token_id', 'N/A')}")
    
    # Strike price
    strike = details.get('strike_price')
    if strike:
        print(f"\n💵 Strike Price: ${strike:,.2f}")
    else:
        print(f"\n💵 Strike Price: Could not determine")
    
    # Time remaining
    time_info = details.get('time_remaining', {})
    print(f"\n⏰ Time Remaining:")
    print(f"  {time_info.get('formatted', 'Unknown')}")
    if not time_info.get('expired', True) and time_info.get('seconds'):
        print(f"  ({time_info['seconds']:,} seconds)")
    
    # End date
    end_date = details.get('end_date')
    if end_date:
        try:
            dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            print(f"  End Date: {dt.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        except:
            print(f"  End Date: {end_date}")
    
    # Orderbook information
    orderbooks = details.get('orderbook', {})
    print(f"\n📊 Orderbook Information:")
    
    # YES token orderbook
    yes_orderbook = orderbooks.get('yes')
    if yes_orderbook and isinstance(yes_orderbook, dict):
        if 'note' in yes_orderbook:
            print(f"  🟢 YES/UP Token Orderbook: {yes_orderbook['note']}")
        elif 'asks' in yes_orderbook:
            print(f"\n  🟢 YES/UP Token Orderbook:")
            asks = yes_orderbook.get('asks', [])[:5]
            bids = yes_orderbook.get('bids', [])[:5]
            
            if asks:
                print(f"    Asks (Sell Orders):")
                for i, ask in enumerate(asks, 1):
                    price = float(ask.get('price', 0))
                    size = float(ask.get('size', 0))
                    print(f"      {i}. ${price:.4f} ({price*100:.1f}%) x {size:.0f}")
            else:
                print(f"    No asks available")
            
            if bids:
                print(f"    Bids (Buy Orders):")
                for i, bid in enumerate(bids, 1):
                    price = float(bid.get('price', 0))
                    size = float(bid.get('size', 0))
                    print(f"      {i}. ${price:.4f} ({price*100:.1f}%) x {size:.0f}")
            else:
                print(f"    No bids available")
        else:
            print(f"  🟢 YES/UP Token Orderbook: Data not available")
    else:
        print(f"  🟢 YES/UP Token Orderbook: Not available")
    
    # NO token orderbook
    no_orderbook = orderbooks.get('no')
    if no_orderbook and isinstance(no_orderbook, dict):
        if 'note' in no_orderbook:
            print(f"  🔴 NO/DOWN Token Orderbook: {no_orderbook['note']}")
        elif 'asks' in no_orderbook:
            print(f"\n  🔴 NO/DOWN Token Orderbook:")
            asks = no_orderbook.get('asks', [])[:5]
            bids = no_orderbook.get('bids', [])[:5]
            
            if asks:
                print(f"    Asks (Sell Orders):")
                for i, ask in enumerate(asks, 1):
                    price = float(ask.get('price', 0))
                    size = float(ask.get('size', 0))
                    print(f"      {i}. ${price:.4f} ({price*100:.1f}%) x {size:.0f}")
            else:
                print(f"    No asks available")
            
            if bids:
                print(f"    Bids (Buy Orders):")
                for i, bid in enumerate(bids, 1):
                    price = float(bid.get('price', 0))
                    size = float(bid.get('size', 0))
                    print(f"      {i}. ${price:.4f} ({price*100:.1f}%) x {size:.0f}")
            else:
                print(f"    No bids available")
        else:
            print(f"  🔴 NO/DOWN Token Orderbook: Data not available")
    else:
        print(f"  🔴 NO/DOWN Token Orderbook: Not available")
    
    print(f"\n{'='*80}")


def main():
    """
    Main function to browse and search Polymarket markets.
    """
    print("="*80)
    print(" "*20 + "POLYMARKET MARKET BROWSER")
    print("="*80)
    
    api = PolymarketMarketsAPI()
    
    while True:
        print("\n\nOptions:")
        print("1. View top markets by volume")
        print("2. Search markets by keyword")
        print("3. Get market by slug")
        print("4. View trending markets")
        print("5. Find current BTC hourly market (detailed)")
        print("6. Exit")
        
        choice = input("\nEnter your choice (1-6): ").strip()
        
        if choice == "1":
            # Top markets by volume
            limit = input("How many markets to show? (default 10): ").strip()
            limit = int(limit) if limit.isdigit() else 10
            
            print(f"\n📈 Fetching top {limit} markets by 24h volume...")
            markets = api.get_markets(limit=limit, order="volume24hr", ascending=False)
            
            print(f"\n{'#':<4} {'Question':<60} {'24h Vol':<12} {'Price':<8}")
            print("-" * 90)
            
            for i, market in enumerate(markets, 1):
                question = market.get('question', 'N/A')
                if len(question) > 57:
                    question = question[:57] + "..."
                
                volume = float(market.get('volume24hr', 0))
                
                # Get YES token price if available
                tokens = market.get('tokens', [])
                yes_token = next((t for t in tokens if t.get('outcome') == 'Yes'), None)
                price = yes_token.get('price', 0) if yes_token else 0
                
                print(f"{i:<4} {question:<60} ${volume:>10,.0f} {price*100:>6.1f}%")
            
            # Option to view details
            detail = input("\nEnter market number for details (or press Enter to skip): ").strip()
            if detail.isdigit() and 1 <= int(detail) <= len(markets):
                print_market_details(markets[int(detail) - 1])
        
        elif choice == "2":
            # Search markets
            query = input("\nEnter search keyword: ").strip()
            if not query:
                print("Please enter a search term.")
                continue
            
            print(f"\n🔍 Searching for '{query}'...")
            results = api.search_markets(query, limit=20)
            
            if not results:
                print("No markets found.")
                continue
            
            print(f"\nFound {len(results)} markets:\n")
            print(f"{'#':<4} {'Question':<70}")
            print("-" * 80)
            
            for i, market in enumerate(results, 1):
                question = market.get('question', 'N/A')
                if len(question) > 67:
                    question = question[:67] + "..."
                print(f"{i:<4} {question}")
            
            # Option to view details
            detail = input("\nEnter market number for details (or press Enter to skip): ").strip()
            if detail.isdigit() and 1 <= int(detail) <= len(results):
                print_market_details(results[int(detail) - 1])
        
        elif choice == "3":
            # Get by slug
            slug = input("\nEnter market slug: ").strip()
            if not slug:
                print("Please enter a slug.")
                continue
            
            print(f"\n🔍 Fetching market '{slug}'...")
            market = api.get_market_by_slug(slug)
            
            if market:
                print_market_details(market)
            else:
                print(f"Market with slug '{slug}' not found.")
        
        elif choice == "4":
            # Trending markets
            print("\n🔥 Fetching trending markets (high liquidity)...")
            markets = api.get_markets(limit=15, order="liquidity", ascending=False)
            
            print(f"\n{'#':<4} {'Question':<60} {'Liquidity':<12}")
            print("-" * 80)
            
            for i, market in enumerate(markets, 1):
                question = market.get('question', 'N/A')
                if len(question) > 57:
                    question = question[:57] + "..."
                
                liquidity = float(market.get('liquidity', 0))
                
                print(f"{i:<4} {question:<60} ${liquidity:>10,.0f}")
            
            # Option to view details
            detail = input("\nEnter market number for details (or press Enter to skip): ").strip()
            if detail.isdigit() and 1 <= int(detail) <= len(markets):
                print_market_details(markets[int(detail) - 1])
        
        elif choice == "5":
            # Find current BTC hourly "up or down" market with full details
            print("\n🔍 Finding current BTC hourly 'Up or Down' market with full details...")
            details = api.get_btc_hourly_market_details()
            
            if details:
                print_btc_hourly_market_details(details)
            else:
                print("\n❌ No active BTC hourly market found!")
                print("This could mean:")
                print("  - No BTC hourly markets are currently active")
                print("  - All current hourly markets have expired")
                print("  - Market format has changed")
                print("  - API connectivity issues")
        
        elif choice == "6":
            print("\n👋 Goodbye!")
            break
        
        else:
            print("\n❌ Invalid choice. Please enter 1-6.")


def export_markets_to_json(filename: str = "markets.json", limit: int = 100):
    """
    Export market data to a JSON file for later analysis.
    
    Args:
        filename: Output filename
        limit: Number of markets to export
    """
    api = PolymarketMarketsAPI()
    markets = api.get_markets(limit=limit)
    
    with open(filename, 'w') as f:
        json.dump(markets, f, indent=2)
    
    print(f"✓ Exported {len(markets)} markets to {filename}")


if __name__ == "__main__":
    # Run the interactive browser
    main()
    
    # Optionally export to JSON (uncomment to use)
    # export_markets_to_json("polymarket_markets.json", limit=100)


def get_hourly_btc_market_details():
    """
    Standalone function to get current BTC hourly market details.
    Convenient for quick access without creating API instance.
    
    Returns:
        Dictionary with comprehensive market details or None if not found
    """
    api = PolymarketMarketsAPI()
    return api.get_btc_hourly_market_details()


def print_current_hourly_btc_market():
    """
    Standalone function to print current BTC hourly market details.
    This is the main function that users can call directly.
    """
    print("🔍 Finding current BTC hourly 'Up or Down' market with full details...")
    
    details = get_hourly_btc_market_details()
    
    if details:
        print_btc_hourly_market_details(details)
        return details
    else:
        print("\n❌ No active BTC hourly market found!")
        print("This could mean:")
        print("  - No BTC hourly markets are currently active")
        print("  - All current hourly markets have expired")
        print("  - Market format has changed")
        print("  - API connectivity issues")
        return None


# Example usage function for testing
def example_usage():
    """
    Example of how to use the new BTC hourly market feature.
    """
    print("="*80)
    print("BTC HOURLY MARKET DETAILS EXAMPLE")
    print("="*80)
    
    # Get comprehensive details
    details = get_hourly_btc_market_details()
    
    if details:
        print(f"✅ Successfully found BTC hourly market!")
        print(f"Market ID: {details.get('market_id')}")
        print(f"YES Token: {details.get('yes_token_id')}")
        print(f"NO Token: {details.get('no_token_id')}")
        print(f"Strike Price: ${details.get('strike_price', 'N/A')}")
        print(f"Time Remaining: {details.get('time_remaining', {}).get('formatted', 'N/A')}")
        
        # Access orderbook data
        orderbooks = details.get('orderbook', {})
        yes_book = orderbooks.get('yes')
        no_book = orderbooks.get('no')
        
        if yes_book and isinstance(yes_book, dict) and 'asks' in yes_book:
            best_ask = yes_book['asks'][0] if yes_book['asks'] else None
            if best_ask:
                print(f"Best YES Ask: ${float(best_ask.get('price', 0)):.4f}")
        
        if no_book and isinstance(no_book, dict) and 'bids' in no_book:
            best_bid = no_book['bids'][0] if no_book['bids'] else None
            if best_bid:
                print(f"Best NO Bid: ${float(best_bid.get('price', 0)):.4f}")
    else:
        print("❌ Could not retrieve BTC hourly market details")
