"""
Limitless Exchange Integration
================================

Complete trading system for Limitless Exchange decentralized prediction markets.

Features:
- Market search and discovery
- Order placement and management (CLOB & AMM markets)
- Real-time price monitoring and tracking
- Portfolio and position management
- EIP-712 signature-based authentication
- WebSocket support for real-time data

Usage:
    from exchanges.limitless.cli import LimitlessCLI
    cli = LimitlessCLI()
    cli.run(['markets', '--search', 'bitcoin'])

Architecture:
- get_markets.py: Market discovery and search
- limitless_order_placer.py: Order execution with EIP-712 signing
- cli.py: Command-line interface

Status: ✅ Production Ready
"""
