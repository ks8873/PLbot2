"""
===============================================================================
POLYMARKET UTILITIES - SHARED FUNCTIONS
===============================================================================

WHAT THIS FILE DOES:
--------------------
This file contains shared utility functions used across multiple modules.
It avoids code duplication and provides common functionality:
• Timezone conversions and datetime utilities
• Market slug generation for BTC hourly markets
• API response parsing helpers
• Common validation functions

WHO USES THIS:
-------------
• get_markets.py - For slug generation and timezone handling
• hourly_btc_market_logger.py - For market discovery utilities
• Any future modules that need these common functions

HOW TO USE:
----------
from shared.utils import generate_btc_hourly_slug, parse_end_date
slug = generate_btc_hourly_slug()  # Get current hour slug
end_time = parse_end_date(market)  # Parse market end time

EXAMPLE:
-------
To generate the current BTC hourly market slug:
from shared.utils import generate_btc_hourly_slug
slug = generate_btc_hourly_slug()
print(f"Current slug: {slug}")
===============================================================================
"""

from datetime import datetime, timezone
from typing import Optional, Dict, List, Tuple
import json

try:
    import pytz
    PYTZ_AVAILABLE = True
except ImportError:
    PYTZ_AVAILABLE = False


def generate_btc_hourly_slug(now: Optional[datetime] = None) -> str:
    """
    Generate Polymarket slug for current hour in ET timezone.
    
    This function creates the slug format used by Polymarket for BTC hourly markets:
    Format: bitcoin-up-or-down-{month}-{day}-{hour}{am/pm}-et
    Example: bitcoin-up-or-down-november-10-11pm-et
    
    Args:
        now: Optional datetime to use (defaults to current UTC time)
        
    Returns:
        String slug for the current hour in ET timezone
    """
    if now is None:
        now = datetime.now(timezone.utc)  # Use UTC by default
    
    # Convert to ET timezone
    try:
        et_tz = pytz.timezone('America/New_York')
        if now.tzinfo is None:
            now = pytz.utc.localize(now)
        et_now = now.astimezone(et_tz)
    except (ImportError, AttributeError):
        # Fallback: use UTC offset approximation if pytz not available
        from datetime import timedelta
        et_offset = timedelta(hours=-5)  # EST offset (approximate, doesn't handle DST)
        et_now = (now - et_offset) if now.tzinfo else now
    
    # Format exactly like Polymarket expects
    month = et_now.strftime('%B').lower()
    day = str(et_now.day)
    hour = str(int(et_now.strftime('%I')))  # Remove leading zero
    am_pm = et_now.strftime('%p').lower()
    
    return f"bitcoin-up-or-down-{month}-{day}-{hour}{am_pm}-et"


def parse_end_date(market: dict) -> Optional[datetime]:
    """
    Parse and normalize end date from market data.
    
    Args:
        market: Market data dictionary from API
        
    Returns:
        datetime object or None if no valid date found
    """
    end_date = market.get("endDate") or market.get("end_date_iso") or market.get("closeTime")
    
    if not end_date:
        return None
    
    try:
        # Handle ISO format with Z suffix
        if end_date.endswith('Z'):
            end_date = end_date.replace('Z', '+00:00')
        
        return datetime.fromisoformat(end_date)
    except (ValueError, TypeError):
        return None


def is_market_active(market: dict, now: Optional[datetime] = None) -> bool:
    """
    Check if a market is still active (not expired).
    
    Args:
        market: Market data dictionary
        now: Optional datetime for comparison (defaults to now)
        
    Returns:
        True if market is active, False otherwise
    """
    if now is None:
        now = datetime.now(timezone.utc)
    
    end_time = parse_end_date(market)
    if not end_time:
        return False
    
    # Ensure both datetimes are timezone-aware
    if end_time.tzinfo is None:
        end_time = end_time.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    
    return end_time > now


def format_time_remaining(end_date: datetime, now: Optional[datetime] = None) -> str:
    """
    Format time remaining until market expiry in human-readable format.
    
    Args:
        end_date: Market expiry datetime
        now: Optional datetime for comparison (defaults to now)
        
    Returns:
        Formatted string like "2h 30m" or "45m"
    """
    if now is None:
        now = datetime.now(timezone.utc)
    
    # Ensure both datetimes are timezone-aware
    if end_date.tzinfo is None:
        end_date = end_date.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    
    time_left = end_date - now
    
    if time_left.total_seconds() <= 0:
        return "Expired"
    
    hours = int(time_left.total_seconds() // 3600)
    minutes = int((time_left.total_seconds() % 3600) // 60)
    
    if hours > 0:
        return f"{hours}h {minutes}m"
    else:
        return f"{minutes}m"


def validate_token_id(token_id: str) -> bool:
    """
    Validate that a token ID looks like a valid Polymarket token ID.
    
    Args:
        token_id: Token ID string to validate
        
    Returns:
        True if appears valid, False otherwise
    """
    if not token_id or not isinstance(token_id, str):
        return False
    
    # Polymarket token IDs are typically 64+ characters
    return len(token_id) >= 64 and token_id.isdigit()


def extract_tokens_from_market(market: dict) -> Optional[list]:
    """
    Extract and validate token IDs from market data.
    
    Args:
        market: Market data dictionary
        
    Returns:
        List of token IDs or None if not found/invalid
    """
    tokens = market.get('clobTokenIds')
    
    if not tokens:
        return None
    
    # Handle case where tokens come as JSON string (common from API)
    if isinstance(tokens, str):
        try:
            tokens = json.loads(tokens)
        except Exception:
            return None
    
    # Ensure we have a list
    if not isinstance(tokens, list):
        return None
    
    # Validate we have at least 2 tokens (YES/UP and NO/DOWN)
    if len(tokens) < 2:
        return None
    
    # Validate token format
    valid_tokens = [t for t in tokens if validate_token_id(t)]
    
    return valid_tokens if len(valid_tokens) >= 2 else None


def resolve_token_alias(token_input: str) -> str:
    """
    Resolve token aliases to actual token IDs.
    
    Supported aliases:
    - hourly_btc_market_yes, hourly_btc_yes -> Current BTC hourly YES token
    - hourly_btc_market_no, hourly_btc_no -> Current BTC hourly NO token
    
    Args:
        token_input: Token ID or alias
        
    Returns:
        Resolved token ID or original input if not an alias
    """
    # Define supported aliases
    yes_aliases = ['hourly_btc_market_yes', 'hourly_btc_yes', 'btc_hourly_yes']
    no_aliases = ['hourly_btc_market_no', 'hourly_btc_no', 'btc_hourly_no']
    
    # Check if input is an alias
    token_lower = token_input.lower().strip()
    
    if token_lower in yes_aliases or token_lower in no_aliases:
        # Import here to avoid circular dependency
        from exchanges.polymarket.get_markets import PolymarketMarketsAPI
        
        api = PolymarketMarketsAPI()
        yes_token, no_token, market = api.get_btc_hourly_market_tokens()
        
        if not yes_token or not no_token:
            raise ValueError(
                f"Could not resolve alias '{token_input}': No active BTC hourly market found. "
                f"Please use a direct token ID or ensure a BTC hourly market is currently active."
            )
        
        if token_lower in yes_aliases:
            print(f"📌 Resolved '{token_input}' -> YES token for: {market.get('question', 'N/A')}")
            return yes_token
        else:
            print(f"📌 Resolved '{token_input}' -> NO token for: {market.get('question', 'N/A')}")
            return no_token
    
    # Not an alias, return as-is
    return token_input


def resolve_market_slug_alias(market_slug_input: str) -> str:
    """
    Resolve market slug aliases to actual market slugs for Limitless Exchange.
    
    Supported aliases:
    - hourly_btc, hourly_btc_market -> Current BTC hourly market slug
    - btc_hourly -> Current BTC hourly market slug
    
    Args:
        market_slug_input: Market slug or alias
        
    Returns:
        Resolved market slug or original input if not an alias
    """
    # Define supported aliases
    btc_aliases = ['hourly_btc', 'hourly_btc_market', 'btc_hourly']
    
    # Check if input is an alias
    slug_lower = market_slug_input.lower().strip()
    
    if slug_lower in btc_aliases:
        # Import here to avoid circular dependency
        from exchanges.limitless.get_markets import LimitlessMarketsAPI
        
        api = LimitlessMarketsAPI()
        current_btc_market = _get_current_limitless_btc_hourly_market(api)
        
        if not current_btc_market:
            raise ValueError(
                f"Could not resolve alias '{market_slug_input}': No active BTC hourly market found on Limitless. "
                f"Please use a direct market slug or ensure a BTC hourly market is currently active."
            )
        
        resolved_slug = current_btc_market.get('slug')
        market_title = current_btc_market.get('title', 'N/A')
        
        print(f"📌 Resolved '{market_slug_input}' -> {resolved_slug}")
        print(f"📊 Market: {market_title}")
        
        return resolved_slug
    
    # Not an alias, return as-is
    return market_slug_input


def _get_current_limitless_btc_hourly_market(api) -> Optional[Dict]:
    """
    Get the current BTC hourly market from Limitless Exchange.
    
    Args:
        api: LimitlessMarketsAPI instance
        
    Returns:
        Current BTC hourly market data or None if not found
    """
    try:
        # Get active markets
        result = api.get_active_markets(limit=20)
        markets = result.get('data', [])
        
        # Filter for BTC "above" markets that are active and not expired
        # Look for the pattern: $BTC above $[price] on [date], [time] UTC?
        btc_markets = []
        for market in markets:
            title = market.get('title', '')
            slug = market.get('slug', '')
            
            # Check if it's a BTC hourly market
            if ('dollarbtc-above' in slug and 
                'BTC' in title and 
                'above' in title and 
                not market.get('expired', False) and
                market.get('status') == 'FUNDED'):
                
                btc_markets.append(market)
        
        if not btc_markets:
            return None
        
        # Sort by creation time to get the most recent
        btc_markets.sort(key=lambda x: x.get('createdAt', ''), reverse=True)
        
        # Return the most recent active BTC hourly market
        return btc_markets[0]
        
    except Exception as e:
        print(f"Error finding current BTC hourly market on Limitless: {e}")
        return None


def is_bitcoin_hourly_market(title: str) -> bool:
    """
    Check if a market title matches Bitcoin hourly "Up or Down" pattern.
    
    Args:
        title: Market title string
        
    Returns:
        True if matches BTC hourly pattern, False otherwise
    """
    import re
    
    t = title.lower()
    has_bitcoin = 'bitcoin' in t or 'btc' in t
    has_up_down = 'up or down' in t or ('up' in t and 'down' in t)
    has_hour = any(x in t for x in ['am', 'pm', ':00', 'hour', '1h']) and bool(re.search(r'\b[0-1]?[0-9](am|pm)\b', t, re.I))
    
    return has_bitcoin and has_up_down and has_hour
