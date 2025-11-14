"""
===============================================================================
LIMITLESS EXCHANGE MARKET DISCOVERY ENGINE
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file finds and retrieves information about markets on Limitless Exchange.
It's your market discovery toolkit that:
• Searches for markets by keywords (bitcoin, crypto, sports, etc.)
• Gets detailed market information (questions, prices, volume)
• Retrieves token IDs needed for trading
• Provides market data in a clean, usable format
• Supports both CLOB and AMM markets

WHO USES THIS:
-------------
• Traders looking for specific markets to trade
• Automated systems that need to find markets programmatically
• Market researchers analyzing Limitless data
• The CLI system uses this to power market search commands

HOW TO USE:
----------
api = LimitlessMarketsAPI()
markets = api.search_markets("bitcoin")          # Find Bitcoin markets
market = api.get_market_by_slug("market-slug")   # Get specific market
active_markets = api.get_active_markets()        # Get all active markets

EXAMPLE:
-------
To find and get market details:
1. Create API instance: api = LimitlessMarketsAPI()
2. Search markets: markets = api.search_markets("crypto")
3. Get market details: market = api.get_market_by_slug(markets[0]['slug'])
4. Use market data for trading
===============================================================================
"""

import requests
import json
import re
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timezone


class LimitlessMarketsAPI:
    """
    Helper class to interact with Limitless Exchange Markets API.
    """
    
    BASE_URL = "https://api.limitless.exchange"
    WS_URL = "wss://ws.limitless.exchange"
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'User-Agent': 'LimitlessTerminal/1.0'
        })
    
    def get_active_markets(
        self,
        page: int = 1,
        limit: int = 10,
        sort_by: str = "newest",
        category_id: Optional[int] = None
    ) -> Dict:
        """
        Get active markets from Limitless Exchange.
        
        Args:
            page: Page number for pagination
            limit: Number of markets to return per page
            sort_by: Sort order (newest, volume, liquidity, etc.)
            category_id: Optional category filter
            
        Returns:
            Dictionary with 'data' (list of markets) and 'totalMarketsCount'
        """
        url = f"{self.BASE_URL}/markets/active"
        if category_id:
            url = f"{self.BASE_URL}/markets/active/{category_id}"
        
        params = {
            "page": page,
            "limit": limit,
            "sortBy": sort_by
        }
        
        response = self.session.get(url, params=params)
        response.raise_for_status()
        return response.json()
    
    def search_markets(self, query: str, limit: int = 10, page: int = 1) -> List[Dict]:
        """
        Search for markets by keyword using semantic search.
        Falls back to client-side filtering if search API returns empty.
        
        Args:
            query: Search query string
            limit: Maximum number of results to return
            page: Page number for pagination
            
        Returns:
            List of matching markets
        """
        # First try the search API
        url = f"{self.BASE_URL}/markets/search"
        params = {
            "query": query,
            "limit": limit,
            "page": page,
            "similarityThreshold": 0.3  # Lower threshold for more results
        }
        
        try:
            response = self.session.get(url, params=params)
            response.raise_for_status()
            result = response.json()
            
            # Handle different response structures
            if isinstance(result, dict):
                markets = result.get('data', result.get('markets', []))
                if markets:
                    return markets
            elif isinstance(result, list):
                if result:
                    return result
        except Exception as e:
            print(f"Search API error: {e}")
        
        # If search returns empty or fails, use active markets with filtering
        print(f"Search API returned no results, filtering active markets for '{query}'...")
        return self._search_active_markets(query, limit)
    
    def _search_active_markets(self, query: str, limit: int = 10) -> List[Dict]:
        """
        Fallback search using active markets endpoint.
        
        Args:
            query: Search query
            limit: Number of results
            
        Returns:
            Filtered list of markets
        """
        try:
            # Get more markets to filter from
            response = self.get_active_markets(limit=50)
            markets = response.get('data', [])
            
            # Filter by query with better matching
            query_lower = query.lower()
            results = []
            
            # Common crypto terms to match
            crypto_terms = {
                'btc': ['bitcoin', 'btc', '$btc', 'bitcoin price'],
                'crypto': ['crypto', 'bitcoin', 'btc', 'eth', 'ethereum', 'sol', 'doge', 'xrp', 'dollar'],
                'bitcoin': ['bitcoin', 'btc', '$btc', 'bitcoin price'],
                'eth': ['ethereum', 'eth', '$eth', 'ethereum price'],
                'sol': ['solana', 'sol', '$sol', 'solana price'],
                'doge': ['dogecoin', 'doge', '$doge', 'dogecoin price'],
                'xrp': ['ripple', 'xrp', '$xrp', 'ripple price']
            }
            
            # Get search terms for the query
            search_terms = crypto_terms.get(query_lower, [query_lower])
            
            for market in markets:
                title = market.get('title', '').lower()
                description = market.get('description', '').lower()
                tags = [tag.lower() for tag in market.get('tags', [])]
                
                # Check if any search term matches
                matches = any(term in title or term in description or any(term in tag for tag in tags) 
                            for term in search_terms)
                
                if matches:
                    results.append(market)
                    if len(results) >= limit:
                        break
            
            return results
        except Exception as e:
            print(f"Fallback search error: {e}")
            return []
    
    def get_market_by_slug(self, slug: str) -> Optional[Dict]:
        """
        Get a specific market by its slug.
        
        Args:
            slug: Market slug (URL-friendly identifier)
            
        Returns:
            Market data or None if not found
        """
        url = f"{self.BASE_URL}/markets/{slug}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching market by slug '{slug}': {e}")
            return None
    
    def get_market_by_address(self, address: str) -> Optional[Dict]:
        """
        Get a specific market by its contract address.
        
        Args:
            address: Market contract address (0x...)
            
        Returns:
            Market data or None if not found
        """
        url = f"{self.BASE_URL}/markets/{address}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching market by address '{address}': {e}")
            return None
    
    def get_orderbook(self, slug: str) -> Optional[Dict]:
        """
        Get the orderbook for a specific market.
        
        Args:
            slug: Market slug identifier
            
        Returns:
            Orderbook with bids and asks
        """
        url = f"{self.BASE_URL}/markets/{slug}/orderbook"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching orderbook for '{slug}': {e}")
            return None
    
    def get_historical_price(
        self,
        slug: str,
        interval: str = "1h",
        from_date: Optional[str] = None,
        to_date: Optional[str] = None
    ) -> Optional[List[Dict]]:
        """
        Get historical price data for a market.
        
        Args:
            slug: Market slug identifier
            interval: Time interval (1h, 6h, 1d, 1w, 1m, all)
            from_date: Start date (ISO format)
            to_date: End date (ISO format)
            
        Returns:
            List of historical price data points
        """
        url = f"{self.BASE_URL}/markets/{slug}/historical-price"
        params = {"interval": interval}
        
        if from_date:
            params["from"] = from_date
        if to_date:
            params["to"] = to_date
        
        try:
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching historical price for '{slug}': {e}")
            return None
    
    def get_market_events(self, slug: str, page: int = 1, limit: int = 20) -> Optional[Dict]:
        """
        Get recent events for a specific market.
        
        Args:
            slug: Market slug identifier
            page: Page number for pagination
            limit: Number of events per page
            
        Returns:
            Market events data
        """
        url = f"{self.BASE_URL}/markets/{slug}/events"
        params = {
            "page": page,
            "limit": limit
        }
        
        try:
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching events for '{slug}': {e}")
            return None
    
    def get_category_counts(self) -> Optional[Dict]:
        """
        Get active market count per category.
        
        Returns:
            Dictionary with category counts and total count
        """
        url = f"{self.BASE_URL}/markets/categories/count"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching category counts: {e}")
            return None
    
    def get_active_slugs(self) -> Optional[List[Dict]]:
        """
        Get active market slugs with metadata.
        
        Returns:
            List of active market and group slugs
        """
        url = f"{self.BASE_URL}/markets/active/slugs"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Error fetching active slugs: {e}")
            return None

    def find_current_btc_hourly_market(self) -> Optional[Dict]:
        """
        Find the current BTC hourly "Up or Down" market on Limitless Exchange.
        Uses the exact same logic as the hourly_btc_market_logger.py to find
        the true hourly BTC markets.
        
        Returns:
            Market dictionary or None if not found
        """
        try:
            # Use the exact same API endpoint and logic as the logger
            url = "https://api.limitless.exchange/markets/active"
            response = self.session.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            markets = data.get('data', [])
            
            # Filter for BTC "above" markets that are active (exact same logic as logger)
            btc_markets = [
                m for m in markets
                if 'dollarbtc-above' in m.get('slug', '') and
                'BTC' in m.get('title', '') and
                'above' in m.get('title', '') and
                not m.get('expired', False)
            ]
            
            if not btc_markets:
                return None
            
            # Find the market with the closest expiry to current time
            current_time = datetime.now(timezone.utc)
            best_market = None
            min_time_diff = float('inf')
            
            for market in btc_markets:
                # Parse expiry time from slug (exact same logic as logger)
                slug = market.get('slug', '')
                slug_match = re.search(r'on-(\w+)-(\d+)-(\d{4})-utc', slug)
                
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
                            expiry_time = datetime(year, month + 1, day, hour, minute, 0, tzinfo=timezone.utc)
                            
                            # Only consider markets that haven't expired yet
                            if expiry_time > current_time:
                                time_diff = abs((expiry_time - current_time).total_seconds())
                                if time_diff < min_time_diff:
                                    min_time_diff = time_diff
                                    best_market = market
                                    
                        except (ValueError, TypeError):
                            continue
            
            # If no future market found, try to find the most recent expired one
            if not best_market and btc_markets:
                for market in btc_markets:
                    slug = market.get('slug', '')
                    slug_match = re.search(r'on-(\w+)-(\d+)-(\d{4})-utc', slug)
                    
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
                            year = 2025
                            try:
                                expiry_time = datetime(year, month + 1, day, hour, minute, 0, tzinfo=timezone.utc)
                                time_diff = abs((expiry_time - current_time).total_seconds())
                                if time_diff < min_time_diff:
                                    min_time_diff = time_diff
                                    best_market = market
                            except (ValueError, TypeError):
                                continue
            
            return best_market
            
        except Exception as e:
            print(f"Error finding current BTC hourly market: {e}")
            return None
    
    def get_btc_hourly_market_tokens(self) -> Tuple[Optional[str], Optional[str], Optional[Dict]]:
        """
        Get YES and NO token IDs for the current BTC hourly market.
        
        Returns:
            Tuple of (yes_token_id, no_token_id, market_dict)
        """
        market = self.find_current_btc_hourly_market()
        if not market:
            return None, None, None
        
        # Extract token information from market
        tokens = market.get('tokens', {})
        yes_token = None
        no_token = None
        
        # Limitless uses a tokens dictionary with 'yes' and 'no' keys
        if isinstance(tokens, dict):
            yes_token = tokens.get('yes')
            no_token = tokens.get('no')
        
        # Fallback to outcomes if tokens dict doesn't exist
        if not yes_token or not no_token:
            outcomes = market.get('outcomes', [])
            for outcome in outcomes:
                outcome_name = outcome.get('name', '').lower()
                token_address = outcome.get('tokenAddress')
                
                if token_address:
                    if 'yes' in outcome_name or 'up' in outcome_name or 'above' in outcome_name:
                        yes_token = token_address
                    elif 'no' in outcome_name or 'down' in outcome_name or 'below' in outcome_name:
                        no_token = token_address
        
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
        
        # Get end date from slug parsing (exact same logic as logger)
        end_date = None
        slug = market.get('slug', '')
        slug_match = re.search(r'on-(\w+)-(\d+)-(\d{4})-utc', slug)
        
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
                    expiry_time = datetime(year, month + 1, day, hour, minute, 0, tzinfo=timezone.utc)
                    end_date = expiry_time.isoformat()
                except (ValueError, TypeError):
                    end_date = None
        
        # Fallback to other fields if slug parsing fails
        if not end_date:
            end_date = (market.get('expirationTimestamp') or 
                       market.get('expiryTime') or 
                       market.get('expiry_time') or 
                       market.get('end_time'))
        
        # Calculate effective strike price (BTC price at hour start)
        strike_price = None
        if end_date:
            strike_price = self._get_effective_limitless_strike(end_date)
        
        # Fallback to title extraction if effective strike fails
        if not strike_price:
            strike_price = self._extract_limitless_strike(market.get('title', ''))
        
        # Calculate time remaining
        time_remaining = self._calculate_time_remaining(end_date)
        
        # Get orderbook data (Limitless supports this)
        orderbook_data = self._get_token_orderbooks(market.get('slug'), yes_token, no_token)
        
        return {
            'market': market,
            'market_id': market.get('id') or market.get('address'),
            'market_slug': market.get('slug'),
            'question': market.get('title'),
            'yes_token_id': yes_token,
            'no_token_id': no_token,
            'strike_price': strike_price,
            'time_remaining': time_remaining,
            'end_date': end_date,
            'orderbook': orderbook_data,
            'volume_24h': market.get('volume', 0),
            'liquidity': market.get('liquidity', 0),
            'active': market.get('status', '').lower() in ['active', 'open', 'funded'],
            'prices': market.get('prices', [])
        }
    
    def _extract_limitless_strike(self, title: str) -> Optional[float]:
        """Extract strike price from Limitless title (exact same logic as logger).
        Example: "$BTC above $109979.22 on Oct 31; 10:00 UTC?"
        """
        match = re.search(r'above \$(\d+[\d,]*(?:\.\d+)?)', title)
        if match:
            return float(match.group(1).replace(',', ''))
        return None
    
    def _get_effective_limitless_strike(self, end_date: str) -> Optional[float]:
        """Get Limitless effective strike by fetching BTC price at hour start."""
        try:
            if isinstance(end_date, str):
                expiry_dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            else:
                # Assume it's a timestamp
                expiry_dt = datetime.fromtimestamp(end_date / 1000, tz=timezone.utc)
            
            hour_start_ms = int((expiry_dt.timestamp() - 3600) * 1000)
            
            # Fetch BTC price at hour start from Binance
            return self._fetch_btc_usd_price_at(hour_start_ms)
        except Exception as e:
            print(f"Warning: Could not fetch effective strike: {e}")
            return None
    
    def _fetch_btc_usd_price_at(self, timestamp_ms: int) -> Optional[float]:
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
    
    def _calculate_time_remaining(self, end_date: str) -> Dict:
        """Calculate time remaining until market resolution."""
        if not end_date:
            return {'seconds': 0, 'formatted': 'Unknown', 'expired': True}
        
        try:
            if isinstance(end_date, str):
                expiry = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            else:
                # Assume it's a timestamp
                expiry = datetime.fromtimestamp(end_date / 1000, tz=timezone.utc)
            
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
    
    def _get_token_orderbooks(self, market_slug: str, yes_token: str, no_token: str) -> Dict:
        """Get orderbook data for YES and NO tokens using Limitless API."""
        orderbooks = {'yes': None, 'no': None}
        
        if market_slug:
            try:
                # Limitless uses market slug for orderbook
                orderbook = self.get_orderbook(market_slug)
                if orderbook:
                    # Limitless orderbook structure might be different
                    # We'll store the raw orderbook for both tokens
                    orderbooks['yes'] = orderbook
                    orderbooks['no'] = orderbook
            except Exception as e:
                orderbooks['yes'] = {'error': str(e)}
                orderbooks['no'] = {'error': str(e)}
        
        return orderbooks


def print_market_details(market: Dict):
    """
    Print detailed information about a market.
    """
    print(f"\n{'='*80}")
    print(f"MARKET: {market.get('title', 'N/A')}")
    print(f"{'='*80}")
    
    print(f"\n📊 Basic Info:")
    print(f"  Slug: {market.get('slug', 'N/A')}")
    print(f"  Address: {market.get('address', 'N/A')}")
    print(f"  Status: {market.get('status', 'N/A')}")
    print(f"  Trade Type: {market.get('tradeType', 'N/A')}")
    print(f"  Market Type: {market.get('marketType', 'N/A')}")
    
    # Deadline
    deadline = market.get('deadline') or market.get('expirationDate')
    if deadline:
        print(f"  Deadline: {deadline}")
    
    # Volume and liquidity
    print(f"\n💰 Trading Info:")
    volume = market.get('volume', market.get('volumeFormatted', '0'))
    liquidity = market.get('liquidity', market.get('liquidityFormatted', '0'))
    oi = market.get('openInterest', market.get('openInterestFormatted', '0'))
    
    print(f"  Volume: ${volume}")
    print(f"  Liquidity: ${liquidity}")
    print(f"  Open Interest: ${oi}")
    
    # Prices
    prices = market.get('prices', [])
    if prices and len(prices) >= 2:
        print(f"\n💰 Current Prices:")
        print(f"  YES: {prices[0]}%")
        print(f"  NO: {prices[1]}%")
    
    # Position IDs (for trading)
    position_ids = market.get('position_ids', [])
    if position_ids:
        print(f"\n🎯 Position IDs for Trading:")
        if len(position_ids) >= 2:
            print(f"  YES Position ID: {position_ids[0]}")
            print(f"  NO Position ID: {position_ids[1]}")
    
    # Description
    description = market.get('description', '')
    if description:
        print(f"\n📝 Description:")
        # Truncate long descriptions
        if len(description) > 200:
            description = description[:200] + "..."
        print(f"  {description}")
    
    # Categories and tags
    categories = market.get('categories', [])
    tags = market.get('tags', [])
    if categories:
        print(f"\n🏷️  Categories: {', '.join(categories)}")
    if tags:
        print(f"🏷️  Tags: {', '.join(tags)}")


def print_btc_hourly_market_details(details: Dict):
    """
    Print comprehensive information about the current BTC hourly market on Limitless.
    
    Args:
        details: Dictionary from get_btc_hourly_market_details()
    """
    print(f"\n{'='*80}")
    print(f"CURRENT BTC HOURLY MARKET DETAILS - LIMITLESS EXCHANGE")
    print(f"{'='*80}")
    
    # Basic market info
    print(f"\n📊 Market Information:")
    print(f"  Question: {details.get('question', 'N/A')}")
    print(f"  Market ID: {details.get('market_id', 'N/A')}")
    print(f"  Market Slug: {details.get('market_slug', 'N/A')}")
    print(f"  Active: {'✅ Yes' if details.get('active') else '❌ No'}")
    
    # Trading info
    print(f"\n💰 Trading Information:")
    print(f"  24h Volume: {details.get('volume_24h', 'N/A')}")
    print(f"  Liquidity: {details.get('liquidity', 'N/A')}")
    
    # Current prices from market
    prices = details.get('prices', [])
    if prices and len(prices) >= 2:
        print(f"\n💰 Current Market Prices:")
        print(f"  YES/UP:   {prices[0]}%")
        print(f"  NO/DOWN:  {prices[1]}%")
    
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
            if isinstance(end_date, str):
                dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            else:
                dt = datetime.fromtimestamp(end_date / 1000, tz=timezone.utc)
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
        elif 'error' in yes_orderbook:
            print(f"  🟢 YES/UP Token Orderbook: Error - {yes_orderbook['error']}")
        elif 'asks' in yes_orderbook or 'bids' in yes_orderbook:
            print(f"\n  🟢 YES/UP Token Orderbook:")
            
            asks = yes_orderbook.get('asks', [])[:5]
            bids = yes_orderbook.get('bids', [])[:5]
            
            if asks:
                print(f"    Asks (Sell Orders):")
                for i, ask in enumerate(asks, 1):
                    price = float(ask.get('price', 0))
                    size = float(ask.get('size', 0))
                    print(f"      {i}. ${price:.4f} x {size:.0f}")
            else:
                print(f"    No asks available")
            
            if bids:
                print(f"    Bids (Buy Orders):")
                for i, bid in enumerate(bids, 1):
                    price = float(bid.get('price', 0))
                    size = float(bid.get('size', 0))
                    print(f"      {i}. ${price:.4f} x {size:.0f}")
            else:
                print(f"    No bids available")
        else:
            # Raw orderbook data - just show it's available
            print(f"  🟢 YES/UP Token Orderbook: ✅ Available (raw data)")
    else:
        print(f"  🟢 YES/UP Token Orderbook: Not available")
    
    # NO token orderbook (same as YES for Limitless)
    no_orderbook = orderbooks.get('no')
    if no_orderbook and isinstance(no_orderbook, dict):
        if 'note' in no_orderbook:
            print(f"  🔴 NO/DOWN Token Orderbook: {no_orderbook['note']}")
        elif 'error' in no_orderbook:
            print(f"  🔴 NO/DOWN Token Orderbook: Error - {no_orderbook['error']}")
        elif 'asks' in no_orderbook or 'bids' in no_orderbook:
            print(f"\n  🔴 NO/DOWN Token Orderbook:")
            
            asks = no_orderbook.get('asks', [])[:5]
            bids = no_orderbook.get('bids', [])[:5]
            
            if asks:
                print(f"    Asks (Sell Orders):")
                for i, ask in enumerate(asks, 1):
                    price = float(ask.get('price', 0))
                    size = float(ask.get('size', 0))
                    print(f"      {i}. ${price:.4f} x {size:.0f}")
            else:
                print(f"    No asks available")
            
            if bids:
                print(f"    Bids (Buy Orders):")
                for i, bid in enumerate(bids, 1):
                    price = float(bid.get('price', 0))
                    size = float(bid.get('size', 0))
                    print(f"      {i}. ${price:.4f} x {size:.0f}")
            else:
                print(f"    No bids available")
        else:
            # Raw orderbook data - just show it's available
            print(f"  🔴 NO/DOWN Token Orderbook: ✅ Available (raw data)")
    else:
        print(f"  🔴 NO/DOWN Token Orderbook: Not available")
    
    print(f"\n{'='*80}")


def main():
    """
    Main function to browse and search Limitless markets.
    """
    print("="*80)
    print(" "*20 + "LIMITLESS MARKET BROWSER")
    print("="*80)
    
    api = LimitlessMarketsAPI()
    
    while True:
        print("\n\nOptions:")
        print("1. View active markets")
        print("2. Search markets by keyword")
        print("3. Get market by slug")
        print("4. View category counts")
        print("5. Find current BTC hourly market (detailed)")
        print("6. Exit")
        
        choice = input("\nEnter your choice (1-6): ").strip()
        
        if choice == "1":
            # Active markets
            limit = input("How many markets to show? (default 10): ").strip()
            limit = int(limit) if limit.isdigit() else 10
            
            print(f"\n📈 Fetching top {limit} active markets...")
            result = api.get_active_markets(limit=limit)
            markets = result.get('data', [])
            
            print(f"\n{'#':<4} {'Title':<60} {'Volume':<12} {'Prices':<15}")
            print("-" * 95)
            
            for i, market in enumerate(markets, 1):
                title = market.get('title', 'N/A')
                if len(title) > 57:
                    title = title[:57] + "..."
                
                volume = market.get('volumeFormatted', market.get('volume', '0'))
                prices = market.get('prices', [])
                price_str = f"Y:{prices[0]}% N:{prices[1]}%" if len(prices) >= 2 else "N/A"
                
                print(f"{i:<4} {title:<60} ${volume:<10} {price_str:<15}")
            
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
            print(f"{'#':<4} {'Title':<70}")
            print("-" * 80)
            
            for i, market in enumerate(results, 1):
                title = market.get('title', 'N/A')
                if len(title) > 67:
                    title = title[:67] + "..."
                print(f"{i:<4} {title}")
            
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
            # Category counts
            print("\n📊 Fetching category counts...")
            counts = api.get_category_counts()
            
            if counts:
                print(f"\nTotal Markets: {counts.get('totalCount', 0)}")
                category_counts = counts.get('category', {})
                if category_counts:
                    print("\nMarkets by Category:")
                    for cat_id, count in category_counts.items():
                        print(f"  Category {cat_id}: {count} markets")
            else:
                print("Could not fetch category counts.")
        
        elif choice == "5":
            # Find current BTC hourly "up or down" market with full details
            print("\n🔍 Finding current BTC hourly 'Up or Down' market on Limitless with full details...")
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


if __name__ == "__main__":
    # Run the interactive browser
    main()


def get_hourly_btc_market_details():
    """
    Standalone function to get current BTC hourly market details on Limitless.
    Convenient for quick access without creating API instance.
    
    Returns:
        Dictionary with comprehensive market details or None if not found
    """
    api = LimitlessMarketsAPI()
    return api.get_btc_hourly_market_details()


def print_current_hourly_btc_market():
    """
    Standalone function to print current BTC hourly market details on Limitless.
    This is the main function that users can call directly.
    """
    print("🔍 Finding current BTC hourly 'Up or Down' market on Limitless with full details...")
    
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
    Example of how to use the new BTC hourly market feature for Limitless.
    """
    print("="*80)
    print("BTC HOURLY MARKET DETAILS EXAMPLE - LIMITLESS EXCHANGE")
    print("="*80)
    
    # Get comprehensive details
    details = get_hourly_btc_market_details()
    
    if details:
        print(f"✅ Successfully found BTC hourly market on Limitless!")
        print(f"Market ID: {details.get('market_id')}")
        print(f"YES Token: {details.get('yes_token_id')}")
        print(f"NO Token: {details.get('no_token_id')}")
        print(f"Strike Price: ${details.get('strike_price', 'N/A')}")
        print(f"Time Remaining: {details.get('time_remaining', {}).get('formatted', 'N/A')}")
        
        # Access orderbook data
        orderbooks = details.get('orderbook', {})
        yes_book = orderbooks.get('yes')
        no_book = orderbooks.get('no')
        
        if yes_book:
            print(f"YES Orderbook: ✅ Available")
        else:
            print(f"YES Orderbook: Not available")
        
        if no_book:
            print(f"NO Orderbook: ✅ Available")
        else:
            print(f"NO Orderbook: Not available")
        
        # Show current prices
        prices = details.get('prices', [])
        if prices and len(prices) >= 2:
            print(f"Current Prices: YES {prices[0]}% | NO {prices[1]}%")
    else:
        print("❌ Could not retrieve BTC hourly market details from Limitless")
