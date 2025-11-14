import requests, json, time, os
from eth_account import Account
from eth_account.messages import encode_defunct, encode_typed_data
from dotenv import load_dotenv
load_dotenv()

API_BASE_URL = os.getenv("API_URL", "https://api.limitless.exchange")
PRIVATE_KEY = os.getenv("LIMITLESS_PRIVATE_KEY", "")
# You MUST provide your own market_slug, token IDs, and parameters below!
trading_params = {
    "sharePrice": 5,      # Price in cents (ex: 65 is $0.65)
    "amount": 1,           # Number of shares
    "firstType": "NO",    # "YES" or "NO"
}
market_data = {
    "tokens": {
        "yes": "YOUR_YES_TOKEN_ID_HERE",
        "no": "36824382332543351348410342981447114557181261690194049984453014967160488094576"
    },
    "slug": "dollarbtc-above-dollar10296963-on-nov-13-1200-utc-1763031602153"
}
CLOB_ADDRESS = os.getenv("CLOB_CFT_ADDR", "0xa4409D988CA2218d956BeEFD3874100F444f0DC3")
ORDER_TYPES = {
    "Order": [
        {"name": "salt", "type": "uint256"}, {"name": "maker", "type": "address"}, {"name": "signer", "type": "address"},
        {"name": "taker", "type": "address"}, {"name": "tokenId", "type": "uint256"}, {"name": "makerAmount", "type": "uint256"},
        {"name": "takerAmount", "type": "uint256"}, {"name": "expiration", "type": "uint256"}, {"name": "nonce", "type": "uint256"},
        {"name": "feeRateBps", "type": "uint256"}, {"name": "side", "type": "uint8"}, {"name": "signatureType", "type": "uint8"}
    ]
}
def get_signing_message(): return requests.get(f"{API_BASE_URL}/auth/signing-message").text
def authenticate(private_key, signing_message):
    hex_message = "0x" + signing_message.encode("utf-8").hex()
    acc = Account.from_key(private_key)
    sig = acc.sign_message(encode_defunct(text=signing_message)).signature.hex()
    
    # Ensure signature has 0x prefix
    if not sig.startswith("0x"):
        sig = "0x" + sig
    
    headers = {"x-account": acc.address, "x-signing-message": hex_message, "x-signature": sig, "Content-Type": "application/json"}
    resp = requests.post(f"{API_BASE_URL}/auth/login", headers=headers, json={"client": "eoa"})
    
    if resp.status_code == 200:
        return resp.cookies.get("limitless_session"), resp.json()
    else:
        raise Exception(f"Authentication failed: {resp.status_code} - {resp.text}")
def create_order_payload(maker_addr, token_id, maker_amt, taker_amt, fee_bps):
    salt = int(time.time() * 1000) + (24 * 60 * 60 * 1000)
    return {"salt": salt, "maker": maker_addr, "signer": maker_addr, "taker": "0x0000000000000000000000000000000000000000",
            "tokenId": str(token_id), "makerAmount": maker_amt, "takerAmount": taker_amt, "expiration": "0",
            "nonce": 0, "feeRateBps": fee_bps, "side": 0, "signatureType": 0}
def get_eip712_domain(): return {
    "name": "Limitless CTF Exchange", "version": "1", "chainId": 8453,
    "verifyingContract": CLOB_ADDRESS
}
def sign_order(order, private_key):
    # Convert payload for signing: tokenId must be integer
    message_data = dict(order)
    message_data['tokenId'] = int(order['tokenId'])
    
    acc = Account.from_key(private_key)
    domain_data = get_eip712_domain()
    encoded = encode_typed_data(domain_data, ORDER_TYPES, message_data)
    signature = acc.sign_message(encoded).signature.hex()
    
    # Ensure signature has 0x prefix
    if not signature.startswith("0x"):
        signature = "0x" + signature
    
    return signature
def place_order():
    signing_message = get_signing_message()
    session_cookie, user_data = authenticate(PRIVATE_KEY, signing_message)
    
    # Debug: Print authentication response structure
    print("Authentication response:", user_data)
    
    price_in_cents = trading_params["sharePrice"]
    amount = trading_params["amount"]
    token = market_data["tokens"]["yes"] if trading_params["firstType"] == "YES" else market_data["tokens"]["no"]
    price_in_dollars = price_in_cents / 100
    maker_amt = round(price_in_dollars * amount * 1000000)
    taker_amt = round(amount * 1000000)
    
    # Use the account address from authentication response
    account_address = user_data.get("account")
    if not account_address:
        # Fallback: derive from private key if account field is missing
        account = Account.from_key(PRIVATE_KEY)
        account_address = account.address
    
    # Handle ownerId - use a default if not present
    owner_id = user_data.get("id")
    if not owner_id:
        print("Warning: 'id' field not found in auth response, using default owner_id")
        owner_id = 1  # Default fallback
    
    order = create_order_payload(account_address, token, maker_amt, taker_amt, user_data.get("rank",{}).get("feeRateBps",0))
    signature = sign_order(order, PRIVATE_KEY)
    full_order = {
        "order": {**order, "price": price_in_dollars, "signature": signature},
        "ownerId": owner_id, "orderType": "GTC", "marketSlug": market_data["slug"]
    }
    headers = {"cookie": f"limitless_session={session_cookie}", "Content-Type": "application/json", "Accept": "application/json"}
    resp = requests.post(f"{API_BASE_URL}/orders", headers=headers, json=full_order)
    print(resp.json())

if __name__ == "__main__":
    assert PRIVATE_KEY, "Set PRIVATE_KEY in environment"
    place_order()
