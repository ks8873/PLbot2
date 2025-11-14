# 🎯 Multi-Exchange Trading System

> **Complete command-line trading system for prediction markets**
> 
> Trade on Polymarket and Limitless Exchange - Bitcoin, elections, sports, and more - all from your terminal!

## 🚀 What Can You Do?

- 🔍 **Find Markets** - Search for any market (Bitcoin, elections, sports, etc.)
- 💰 **Place Trades** - Buy/sell orders with limit or market execution
- 🛡️ **Safe Trading** - Order confirmation prompts prevent accidental trades
- 📊 **Get Prices** - Real-time pricing and order book data
- ⏰ **BTC Hourly** - Special feature for Bitcoin hourly "Up or Down" markets
- 📈 **Monitor Arbitrage** - Track price differences across exchanges
- 🎯 **Smart Aliases** - Use short names instead of long market identifiers

## 🎬 Quick Start (3 Minutes)

### 1. Setup
```bash
# Clone and setup
git clone <repository-url>
cd Poly_limitless_trade
pip install -r requirements.txt

# Add your API credentials
cp .env.example .env
# Edit .env with your API keys for both exchanges
```

### 2. First Trade
```bash
# Make executable
chmod +x poly

# Find Bitcoin markets on both exchanges
./poly --exchange polymarket markets --search "bitcoin"
./poly --exchange limitless markets --search "crypto"

# Get the current BTC hourly market (using aliases!)
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange limitless get-price --market-slug hourly_btc

# Place your first trade
./poly --exchange polymarket place-limit \
  --token-id hourly_btc_yes --price 0.55 --size 10 --side BUY

./poly --exchange limitless place-order \
  --market-slug hourly_btc --price 0.55 --amount 10 --side BUY --type GTC
```

### 3. Check Your Trade
```bash
# See your orders
./poly --exchange polymarket orders
./poly --exchange limitless orders

# Check current price
./poly --exchange polymarket get-price --token-id hourly_btc_yes --show-orderbook
./poly --exchange limitless get-price --market-slug hourly_btc --show-orderbook
```

## 🏗️ System Components

| Component | Status | Description |
|-----------|--------|-------------|
| **Polymarket Integration** | ✅ Complete | Full trading on Polymarket CLOB |
| **Limitless Exchange** | ✅ Complete | Full trading on Limitless Exchange |
| **Token Alias System** | ✅ Complete | Smart aliases for BTC hourly markets |
| **Market Slug Aliases** | ✅ Complete | Smart aliases for Limitless markets |
| **Arbitrage Monitor** | ✅ Complete | Cross-exchange price tracking |
| **Multi-Exchange CLI** | ✅ Complete | Unified interface for both exchanges |

## 📋 Quick Command Reference

### 🔍 Market Discovery
```bash
# Search markets
./poly --exchange polymarket markets --search "bitcoin"
./poly --exchange limitless markets --search "crypto"

# Get active markets
./poly --exchange polymarket active --limit 10
./poly --exchange limitless active --limit 10

# Get market details
./poly --exchange polymarket get-market --market-id [ID]
./poly --exchange limitless get-market --market-slug [SLUG]
```

### 💰 Trading Commands
```bash
# Get prices
./poly --exchange polymarket get-price --token-id [TOKEN_ID]
./poly --exchange limitless get-price --market-slug [SLUG]

# Place orders
./poly --exchange polymarket place-limit --token-id [TOKEN_ID] --price 0.55 --size 10 --side BUY
./poly --exchange limitless place-order --market-slug [SLUG] --price 0.55 --amount 10 --side BUY --type GTC

# View orders
./poly --exchange polymarket orders
./poly --exchange limitless orders

# Cancel orders
./poly --exchange polymarket cancel --order-id [ORDER_ID]
./poly --exchange limitless cancel-all --market-slug [SLUG]
```

### 👤 Portfolio Management
```bash
# Polymarket
./poly --exchange polymarket balance
./poly --exchange polymarket positions
./poly --exchange polymarket trades

# Limitless
./poly --exchange limitless positions
./poly --exchange limitless trades
```

### 🎯 Smart Aliases
```bash
# Polymarket token aliases
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange polymarket get-price --token-id hourly_btc_no

# Limitless market slug aliases
./poly --exchange limitless get-market --market-slug hourly_btc
./poly --exchange limitless get-market --market-slug btc_hourly
./poly --exchange limitless get-market --market-slug hourly_btc_market
```

## 📁 File Structure

```
Poly_limitless_trade/
├── cli.py                          # Main CLI entry point
├── poly                            # Executable script
├── .env.example                    # Environment variables template
├── requirements.txt                # Python dependencies
├── COMMAND_REFERENCE.md            # Complete command reference
├── DOCUMENTATION.md                # Detailed technical documentation
├── shared/
│   └── utils.py                    # Shared utilities and alias systems
├── exchanges/
│   ├── polymarket/
│   │   ├── cli.py                  # Polymarket CLI commands
│   │   ├── get_markets.py          # Market discovery
│   │   └── polymarket_order_placer.py # Order placement
│   └── limitless/
│       ├── cli.py                  # Limitless CLI commands
│       ├── get_markets.py          # Market discovery
│       └── limitless_order_placer.py # Order placement
└── hourly_btc_market_logger.py     # Arbitrage monitoring tool
```

## 🔧 Configuration

### Environment Variables
Create a `.env` file with your credentials:

```bash
# Polymarket Configuration
POLYMARKET_PRIVATE_KEY=your_private_key_here
POLYMARKET_FUNDER_ADDRESS=your_funder_address
POLYMARKET_SIGNATURE_TYPE=ethereum

# Limitless Exchange Configuration
LIMITLESS_PRIVATE_KEY=your_private_key_here
LIMITLESS_CHAIN_ID=8453
```

### Installation
```bash
# Install dependencies
pip install -r requirements.txt

# Make CLI executable
chmod +x poly

# Test installation
./poly --exchange polymarket active --limit 1
./poly --exchange limitless active --limit 1
```

## 🎯 Key Features

### 1. Dual Exchange Support
- **Polymarket**: Largest prediction market platform
- **Limitless Exchange**: Newer platform with better UX
- **Unified Interface**: Same command structure for both

### 2. Smart Alias Systems
- **Token Aliases**: `hourly_btc_yes` → current Polymarket BTC hourly token
- **Market Slug Aliases**: `hourly_btc` → current Limitless BTC hourly market
- **Auto-Update**: Always points to current active market

### 3. Arbitrage Monitoring
```bash
# Start cross-exchange monitoring
python hourly_btc_market_logger.py

# Data saved to: Hourly_BTC_market_data.csv
```

### 4. Real-time Price Tracking
```bash
# Watch prices continuously
watch -n 5 './poly --exchange polymarket get-price --token-id hourly_btc_yes'
watch -n 5 './poly --exchange limitless get-price --market-slug hourly_btc'
```

## 📊 Exchange Differences

| Feature | Polymarket | Limitless |
|---------|-----------|-----------|
| **Identifier Type** | Token IDs | Market Slugs |
| **Order Types** | Limit, Market | Limit, Market (GTC/IOC) |
| **Authentication** | API Keys | EIP-712 Signing |
| **Market Types** | Binary (0-100) | Binary (0-100) |
| **Aliases** | Token-based | Market slug-based |

## 🚀 Advanced Usage

### 1. Cross-Exchange Arbitrage
```bash
# Compare BTC prices across exchanges
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange limitless get-price --market-slug hourly_btc

# Place arbitrage trades if opportunity exists
./poly --exchange polymarket place-limit --token-id hourly_btc_yes --price 0.60 --size 10 --side BUY
./poly --exchange limitless place-order --market-slug hourly_btc --price 0.40 --amount 10 --side SELL --type GTC
```

### 2. Automated Monitoring
```bash
# Run the arbitrage logger
python hourly_btc_market_logger.py 10  # Check every 10 seconds

# Monitor specific markets
./poly --exchange polymarket markets --search "election" --watch
./poly --exchange limitless markets --search "crypto" --watch
```

### 3. Portfolio Management
```bash
# Check all positions
./poly --exchange polymarket positions
./poly --exchange limitless positions

# View trade history
./poly --exchange polymarket trades --limit 50
./poly --exchange limitless trades --limit 50
```

## 🆘 Troubleshooting

### Common Issues

**Authentication Failed**
```bash
# Check .env file
cat .env | grep -E "(POLYMARKET|LIMITLESS)_PRIVATE_KEY"

# Re-export variables
source .env
```

**Market Not Found**
```bash
# Use search to find correct identifiers
./poly --exchange polymarket markets --search "your search"
./poly --exchange limitless markets --search "your search"

# Use aliases for BTC hourly markets
./poly --exchange polymarket get-price --token-id hourly_btc_yes
./poly --exchange limitless get-market --market-slug hourly_btc
```

**Order Placement Failed**
```bash
# Check price range (must be 0.01-0.99)
# Verify market is active
# Ensure sufficient balance
```

### Debug Mode
```bash
# Enable debug logging
export DEBUG=1
./poly --exchange polymarket active --limit 1
```

## 📁 Project Structure

```
Poly_limitless_trade/
├── 📄 Documentation
│   ├── README.md                    # Main overview & quick start
│   ├── COMMAND_REFERENCE.md         # Complete command list
│   └── CLEANUP_ANALYSIS.md          # Cleanup analysis & recommendations
│
├── 🐍 Core Python Files
│   ├── cli.py                       # Main CLI entry point
│   ├── poly                         # Executable script
│   ├── .env.example                 # Environment template
│   ├── requirements.txt             # Dependencies
│   └── hourly_btc_market_logger.py # Arbitrage monitor
│
├── 📦 Shared Utilities
│   └── shared/
│       └── utils.py                 # Common functions & aliases
│
└── 🏢 Exchange Implementations
    ├── exchanges/
    │   ├── polymarket/
    │   │   ├── cli.py               # Polymarket CLI
    │   │   ├── get_markets.py       # Market discovery
    │   │   └── polymarket_order_placer.py # Order placement
    │   └── limitless/
    │       ├── cli.py               # Limitless CLI
    │       ├── get_markets.py       # Market discovery
    │       └── limitless_order_placer.py # Order placement
    └── __init__.py                   # Package init
```

### 🧹 Code Quality

| Check | Status | Details |
|-------|--------|---------|
| **TODO/FIXME comments** | ✅ Clean | None found |
| **Unused imports** | ✅ Clean | All imports used |
| **Duplicate functions** | ✅ Clean | No duplicates |
| **Dead code** | ✅ Clean | No unused code |
| **Circular imports** | ✅ Clean | None detected |

## 📚 Documentation

- **📋 Command Reference**: `COMMAND_REFERENCE.md` - Complete command list

## 🤝 Contributing

1. Fork the repository
2. Create feature branch
3. Add tests for new features
4. Submit pull request

## 📄 License

MIT License - see LICENSE file for details

---

**Happy Trading! 🚀**

*For complete command reference, see: `COMMAND_REFERENCE.md`*
