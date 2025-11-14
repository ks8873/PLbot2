# 🚀 Multi-Exchange Trading CLI - Complete Command Reference

## 📖 Overview

This document provides a comprehensive reference for all CLI commands across both Polymarket and Limitless Exchange. Use this as your quick guide for trading operations.

## 🏗️ Global Structure

```bash
./poly --exchange [EXCHANGE] [COMMAND] [OPTIONS]
```

**Supported Exchanges:**
- `polymarket` - Polymarket prediction markets
- `limitless` - Limitless Exchange prediction markets

---

# ⚡ BTC HOURLY TRADING QUICK REFERENCE

## 📊 Polymarket BTC Hourly
```bash
# Get current market
./poly --exchange polymarket btc-hourly

# Buy YES shares (limit order)
./poly --exchange polymarket place-limit \
  --token-id hourly_btc_yes --price 0.55 --shares 10 --side BUY

# Sell YES shares (limit order)  
./poly --exchange polymarket place-limit \
  --token-id hourly_btc_yes --price 0.65 --shares 5 --side SELL

# Buy YES shares (market order) - specify USDC amount to spend
./poly --exchange polymarket place-market \
  --token-id hourly_btc_yes --usdc-amount 10 --side BUY

# Sell YES shares (market order) - specify number of shares to sell
./poly --exchange polymarket place-market \
  --token-id hourly_btc_yes --shares 5 --side SELL
```

## 🌊 Limitless BTC Hourly  
```bash
# Get current market
./poly --exchange limitless btc-hourly

# Buy YES shares (limit order)
./poly --exchange limitless place-limit \
  --market-slug btc_hourly --price 0.05 --shares 5 --side BUY --share-type YES

# Sell YES shares (limit order)
./poly --exchange limitless place-limit \
  --market-slug btc_hourly --price 0.10 --shares 3 --side SELL --share-type YES

# Buy YES shares (market order)
./poly --exchange limitless place-market \
  --market-slug btc_hourly --usdc 10 --side BUY --share-type YES

# Sell YES shares (market order)
./poly --exchange limitless place-market \
  --market-slug btc_hourly --shares 5 --side SELL --share-type YES
```

**Key Differences:**
- **Polymarket**: Uses `--token-id`, `--size` (always shares)
- **Limitless**: Uses `--market-slug`, `--shares` for limit, `--usdc/--shares` for market

---

# 📊 POLYMARKET COMMANDS

## 🔍 Market Discovery

### Search Markets
```bash
./poly --exchange polymarket markets --search "bitcoin"
./poly --exchange polymarket markets --search "crypto" --limit 10
```

### Get Active Markets
```bash
./poly --exchange polymarket active --limit 20
```

### Get Market Details
```bash
./poly --exchange polymarket get-market --market-id [MARKET_ID]
```

### Get Current Price
```bash
./poly --exchange polymarket get-price --token-id [TOKEN_ID]
./poly --exchange polymarket get-price --token-id [TOKEN_ID] --show-orderbook
```

### BTC Hourly Markets (Special Feature)
```bash
# Get comprehensive BTC hourly market details (NEW)
./poly --exchange polymarket btc-hourly

# Get token IDs only
./poly --exchange polymarket btc-hourly --tokens-only

# Get market details with live prices
./poly --exchange polymarket btc-hourly --show-prices

# Get prices using token aliases
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange polymarket get-price --token-id hourly_btc_no

# Direct function usage (Python)
from exchanges.polymarket.get_markets import print_current_hourly_btc_market
print_current_hourly_btc_market()

# Get details as dictionary
from exchanges.polymarket.get_markets import get_hourly_btc_market_details
details = get_hourly_btc_market_details()
```

**New Feature Details:**
- ✅ **Market ID & Slug**: Unique identifiers for the market
- ✅ **YES/NO Token IDs**: Trading tokens for both outcomes  
- ✅ **Strike Price**: Extracted BTC price threshold from market title
- ✅ **Time Remaining**: Countdown until market resolution (e.g., "45m 30s")
- ✅ **Orderbook Data**: Full bid/ask orders for both YES and NO tokens
- ✅ **Volume & Liquidity**: 24h trading volume and market liquidity
- ✅ **Live Prices**: Real-time market prices when requested

**Supported Aliases:**
- `hourly_btc` → Current BTC hourly market
- `hourly_btc_market` → Current BTC hourly market  
- `btc_hourly` → Current BTC hourly market

## 💰 Order Management

### Place Limit Order
```bash
./poly --exchange polymarket place-limit \
  --token-id [TOKEN_ID] \
  --price 0.55 \
  --size 10 \
  --side BUY

# Side options: BUY, SELL
```

### Place Market Order
```bash
./poly --exchange polymarket place-market \
  --token-id [TOKEN_ID] \
  --size 10 \
  --side BUY
```

### View Orders
```bash
./poly --exchange polymarket orders
./poly --exchange polymarket orders --token-id [TOKEN_ID]
```

### Cancel Orders
```bash
./poly --exchange polymarket cancel --order-id [ORDER_ID]
./poly --exchange polymarket cancel-all
```

## 👤 Portfolio Management

### View Balance
```bash
./poly --exchange polymarket balance
```

### View Positions
```bash
./poly --exchange polymarket positions
```

### View Trade History
```bash
./poly --exchange polymarket trades
```

---

# 🌊 LIMITLESS EXCHANGE COMMANDS

## 🔍 Market Discovery

### Search Markets
```bash
./poly --exchange limitless markets --search "crypto"
./poly --exchange limitless markets --search "bitcoin" --limit 10
```

### Get Active Markets
```bash
./poly --exchange limitless active --limit 20
```

### Get Market Details
```bash
./poly --exchange limitless get-market --market-slug [MARKET_SLUG]
./poly --exchange limitless get-market --market-slug [MARKET_SLUG] --show-orderbook
```

### Get Current Price
```bash
./poly --exchange limitless get-price --market-slug [MARKET_SLUG]
./poly --exchange limitless get-price --market-slug [MARKET_SLUG] --show-orderbook
```

### BTC Hourly Markets (Special Feature)
```bash
# Get comprehensive BTC hourly market details (NEW)
./poly --exchange limitless btc-hourly

# Get token IDs only
./poly --exchange limitless btc-hourly --tokens-only

# Get market details with live prices and spread
./poly --exchange limitless btc-hourly --show-prices

# Direct function usage (Python)
from exchanges.limitless.get_markets import print_current_hourly_btc_market
print_current_hourly_btc_market()

# Get details as dictionary
from exchanges.limitless.get_markets import get_hourly_btc_market_details
details = get_hourly_btc_market_details()
```

**New Feature Details:**
- ✅ **Market ID & Slug**: Unique identifiers for the market
- ✅ **YES/NO Token IDs**: Trading tokens for both outcomes  
- ✅ **Strike Price**: Extracted BTC price threshold from market title
- ✅ **Time Remaining**: Countdown until market resolution (e.g., "4d 3h 9m")
- ✅ **Orderbook Data**: Full bid/ask orders for both YES and NO tokens
- ✅ **Volume & Liquidity**: 24h trading volume and market liquidity
- ✅ **Live Prices**: Real-time market prices with spread calculation
- ✅ **Full Orderbook**: Complete orderbook with price levels and sizes

**Interactive Usage:**
```bash
# Run get_markets.py directly for interactive browsing
python exchanges/limitless/get_markets.py
# Choose option 5 for BTC hourly market details
```

**Legacy Aliases (Still Supported):**
```bash
./poly --exchange limitless get-market --market-slug hourly_btc
./poly --exchange limitless get-market --market-slug btc_hourly
./poly --exchange limitless get-market --market-slug hourly_btc_market
```

## 💰 Order Management

### Place Limit Order
```bash
./poly --exchange limitless place-limit \
  --market-slug [MARKET_SLUG] \
  --price 0.55 \
  --shares 10 \
  --side BUY \
  --share-type YES \
  --type GTC

# Parameters:
# --market-slug: Market identifier (e.g., btc_hourly)
# --price: Price per share in dollars (0.01 to 0.99)
# --shares: Number of shares to trade (always shares for limit orders)
# --side: BUY or SELL
# --share-type: YES or NO
# --type: GTC (Good Till Canceled) or FOK (Fill Or Kill)
```

### Place Market Order
```bash
# BUY orders (use --usdc for USDC amount)
./poly --exchange limitless place-market \
  --market-slug [MARKET_SLUG] \
  --usdc 10 \
  --side BUY \
  --share-type YES

# SELL orders (use --shares for number of shares)
./poly --exchange limitless place-market \
  --market-slug [MARKET_SLUG] \
  --shares 5 \
  --side SELL \
  --share-type YES

# Parameters:
# --market-slug: Market identifier (e.g., btc_hourly)
# --usdc: USDC amount to spend (for BUY orders only)
# --shares: Number of shares to sell (for SELL orders only)
# --side: BUY or SELL
# --share-type: YES or NO
# --type: Automatically set to FOK (Fill Or Kill)

# Executes immediately at best available price
# BUY orders: Use --usdc to specify USDC to spend (e.g., 10 = $10 USDC)
# SELL orders: Use --shares to specify number of shares to sell (e.g., 5 = 5 shares)
```

### View Orders
```bash
./poly --exchange limitless orders
./poly --exchange limitless orders --market-slug [MARKET_SLUG]
```

### Cancel Orders
```bash
./poly --exchange limitless cancel --order-id [ORDER_ID]
./poly --exchange limitless cancel-all --market-slug [MARKET_SLUG]
```

## 👤 Portfolio Management

### View Positions
```bash
./poly --exchange limitless positions
```

### View Trade History
```bash
./poly --exchange limitless trades
```

---

# 🎯 ALIAS SYSTEMS

## Polymarket Token Aliases
| Alias | Resolves To | Usage |
|-------|-------------|-------|
| `hourly_btc_yes` | Current BTC hourly YES token | `--token-id hourly_btc_yes` |
| `hourly_btc_no` | Current BTC hourly NO token | `--token-id hourly_btc_no` |
| `btc_hourly_yes` | Alternative YES alias | `--token-id btc_hourly_yes` |
| `btc_hourly_no` | Alternative NO alias | `--token-id btc_hourly_no` |

## Limitless Market Slug Aliases
| Alias | Resolves To | Usage |
|-------|-------------|-------|
| `hourly_btc` | Current BTC hourly market slug | `--market-slug hourly_btc` |
| `btc_hourly` | Alternative alias | `--market-slug btc_hourly` |
| `hourly_btc_market` | Alternative alias | `--market-slug hourly_btc_market` |

---

# 📋 QUICK COMMAND CHEAT SHEET

## 🏃‍♂️ Quick Start Commands

### Check BTC Prices (Both Exchanges)
```bash
# Polymarket
./poly --exchange polymarket get-price --token-id hourly_btc_yes

# Limitless
./poly --exchange limitless get-price --market-slug hourly_btc
```

### Find Markets
```bash
# Polymarket
./poly --exchange polymarket markets --search "bitcoin"

# Limitless
./poly --exchange limitless markets --search "crypto"
```

### Place Quick Orders
```bash
# Polymarket - Buy YES on BTC hourly
./poly --exchange polymarket place-limit \
  --token-id hourly_btc_yes --price 0.55 --size 10 --side BUY

# Limitless - Limit order on BTC hourly
./poly --exchange limitless place-limit \
  --market-slug hourly_btc --price 0.55 --shares 10 \
  --side BUY --share-type YES --type GTC

# Limitless - Market order on BTC hourly
./poly --exchange limitless place-market \
  --market-slug hourly_btc --usdc 10 \
  --side BUY --share-type YES
```

### Check Portfolio
```bash
# Polymarket
./poly --exchange polymarket balance
./poly --exchange polymarket positions

# Limitless
./poly --exchange limitless positions
```

---

# 🔄 COMMON WORKFLOWS

## 1. Daily BTC Trading Workflow
```bash
# 1. Check current BTC hourly markets
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange limitless get-price --market-slug hourly_btc

# 2. Compare prices for arbitrage
./poly --exchange polymarket get-price --token-id hourly_btc_yes --show-orderbook
./poly --exchange limitless get-price --market-slug hourly_btc --show-orderbook

# 3. Place orders if opportunity exists
# Limit orders
./poly --exchange polymarket place-limit --token-id hourly_btc_yes --price 0.60 --size 10 --side BUY
./poly --exchange limitless place-limit \
  --market-slug hourly_btc --price 0.40 --amount 10 \
  --side SELL --share-type YES --type GTC

# Or market orders for immediate execution
./poly --exchange polymarket place-market --token-id hourly_btc_yes --size 10 --side BUY
./poly --exchange limitless place-market \
  --market-slug hourly_btc --amount 10 \
  --side SELL --share-type YES
```

## 2. Market Research Workflow
```bash
# 1. Search for crypto markets
./poly --exchange polymarket markets --search "crypto" --limit 20
./poly --exchange limitless markets --search "crypto" --limit 20

# 2. Get detailed market information
./poly --exchange polymarket get-market --market-id [ID]
./poly --exchange limitless get-market --market-slug [SLUG]

# 3. Check current prices and liquidity
./poly --exchange polymarket get-price --token-id [TOKEN_ID] --show-orderbook
./poly --exchange limitless get-price --market-slug [SLUG] --show-orderbook
```

## 3. Order Management Workflow
```bash
# 1. Check current orders
./poly --exchange polymarket orders
./poly --exchange limitless orders

# 2. Cancel specific orders
./poly --exchange polymarket cancel --order-id [ORDER_ID]
./poly --exchange limitless cancel --order-id [ORDER_ID]

# 3. Cancel all orders (emergency)
./poly --exchange polymarket cancel-all
./poly --exchange limitless cancel-all --market-slug [SLUG]
```

---

# 📊 COMMAND COMPARISON

| Task | Polymarket Command | Limitless Command |
|------|-------------------|-------------------|
| **Search Markets** | `markets --search "term"` | `markets --search "term"` |
| **Get Active Markets** | `active --limit N` | `active --limit N` |
| **Get Market Details** | `get-market --market-id ID` | `get-market --market-slug SLUG` |
| **Get Price** | `get-price --token-id TOKEN` | `get-price --market-slug SLUG` |
| **Place Limit Order** | `place-limit --token-id TOKEN` | `place-limit --market-slug SLUG` |
| **Place Market Order** | `place-market --token-id TOKEN` | `place-market --market-slug SLUG` |
| **View Orders** | `orders` | `orders` |
| **Cancel All** | `cancel-all` | `cancel-all --market-slug SLUG` |
| **View Positions** | `positions` | `positions` |
| **View Balance** | `balance` | (Not available) |
| **Trade History** | `trades` | `trades` |

---

# 🎮 TIPS & TRICKS

## 1. Use Aliases for Speed
```bash
# Instead of copying long tokens/slugs
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange limitless get-price --market-slug hourly_btc
```

## 2. Chain Commands for Analysis
```bash
# Quick price comparison
./poly --exchange polymarket get-price --token-id hourly_btc_yes && \
./poly --exchange limitless get-price --market-slug hourly_btc
```

## 3. Use Orderbook for Better Pricing
```bash
# Always check orderbook before placing large orders
./poly --exchange polymarket get-price --token-id [TOKEN] --show-orderbook
./poly --exchange limitless get-price --market-slug [SLUG] --show-orderbook
```

## 4. Monitor Multiple Markets
```bash
# Watch several markets simultaneously
watch -n 5 './poly --exchange polymarket get-price --token-id hourly_btc_yes'
watch -n 5 './poly --exchange limitless get-price --market-slug hourly_btc'
```

---

# 🆘 TROUBLESHOOTING

## Common Issues & Solutions

### Authentication Errors
```bash
# Check .env file is configured
cat .env | grep -E "(POLYMARKET|LIMITLESS)_PRIVATE_KEY"

# Re-export environment variables
source .env
```

### Market Not Found
```bash
# Use search to find correct identifiers
./poly --exchange polymarket markets --search "your search term"
./poly --exchange limitless markets --search "your search term"
```

### Order Placement Fails
```bash
# Check price is between 0.01 and 0.99
# Ensure sufficient balance
# Verify market is still active
```

### Alias Resolution Fails
```bash
# Check if market is active
./poly --exchange polymarket btc-hourly
./poly --exchange limitless get-market --market-slug hourly_btc
```

---

# 📚 REFERENCE LINKS

- **Main Documentation**: `DOCUMENTATION.md`
- **Setup Guide**: `README.md`
- **Polymarket Token Aliases**: `TOKEN_ALIASES.md`
- **Limitless Market Aliases**: `MARKET_SLUG_ALIASES.md`
- **Limitless Setup**: `LIMITLESS_SETUP.md`

---

*Last updated: November 2025*  
*Version: 1.0*
