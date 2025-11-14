#!/usr/bin/env python3
"""
===============================================================================
MULTI-EXCHANGE TRADING TERMINAL
===============================================================================

WHAT THIS FILE DOES:
--------------------
This is the main command-line interface for trading on multiple exchanges.
It supports:
• Polymarket - Prediction markets for real-world events
• Limitless - Decentralized trading protocol
• Unified commands across all exchanges

WHO USES THIS:
-------------
• Traders wanting access to multiple prediction markets
• Arbitrage traders comparing prices across exchanges
• Automated trading systems
• Market researchers

HOW TO USE:
----------
./poly --exchange polymarket markets --search "bitcoin"
./poly --exchange limitless markets --search "btc"
./poly btc-hourly --exchange polymarket --show-prices

EXAMPLE:
-------
To trade BTC hourly on Polymarket:
1. ./poly --exchange polymarket btc-hourly --show-prices
2. ./poly --exchange polymarket place-limit --token-id [TOKEN] --price 0.55 --size 10 --side BUY
===============================================================================
"""

import argparse
import sys
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Add the project root to Python path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "shared"))

def load_exchange_module(exchange_name):
    """Dynamically load the appropriate exchange module."""
    try:
        if exchange_name.lower() == "polymarket":
            from exchanges.polymarket.cli import PolymarketCLI
            return PolymarketCLI()
        elif exchange_name.lower() == "limitless":
            from exchanges.limitless.cli import LimitlessCLI
            return LimitlessCLI()
        else:
            print(f"❌ Unsupported exchange: {exchange_name}")
            print(f"Supported exchanges: polymarket, limitless")
            return None
    except ImportError as e:
        print(f"❌ Could not load {exchange_name} module: {e}")
        return None

def main():
    """Main CLI entry point."""
    # Default to polymarket
    exchange = "polymarket"
    remaining_args = sys.argv[1:]
    
    # Check for exchange argument
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg in ["--exchange", "-e"] and i + 1 < len(sys.argv):
            exchange = sys.argv[i + 1]
            # Remove exchange args from remaining
            remaining_args = sys.argv[1:i-1] + sys.argv[i+2:]
            break
    
    # Load the appropriate exchange CLI
    exchange_cli = load_exchange_module(exchange)
    if not exchange_cli:
        sys.exit(1)
    
    # Let the exchange CLI handle the remaining arguments
    exchange_cli.run(remaining_args)

if __name__ == "__main__":
    main()
