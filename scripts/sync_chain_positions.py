"""Sync DB with actual chain positions.

Queries all conditional token balances from Polymarket data API.
"""

import asyncio
import sqlite3
import os
import urllib.request
import json
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()

from eth_account import Account


def get_wallet_address():
    """Get wallet address from private key."""
    pk = os.environ.get("POLYGON_PRIVATE_KEY")
    if not pk:
        raise ValueError("POLYGON_PRIVATE_KEY not set")
    account = Account.from_key(pk)
    return account.address


def get_chain_positions(wallet: str):
    """Query positions from Polymarket data API."""
    
    # Try multiple endpoints
    endpoints = [
        f"https://data-api.polymarket.com/positions?user={wallet.lower()}",
        f"https://clob.polymarket.com/positions?user={wallet.lower()}",
        f"https://gamma-api.polymarket.com/query?query={{positions(where:{{user:\"{wallet.lower()}\"}}){{id,market{{question}},outcome,size,avgPrice}}}}",
    ]
    
    for url in endpoints:
        try:
            headers = {"User-Agent": "WeatherBot/1.0"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
                if data:
                    print(f"Found data from: {url[:50]}...")
                    return data
        except Exception as e:
            print(f"Endpoint failed ({url[:30]}...): {e}")
            continue
    
    return []


def get_db_positions():
    """Get all open positions from DB."""
    conn = sqlite3.connect('data/live_trading.db')
    conn.row_factory = sqlite3.Row
    
    rows = conn.execute("""
        SELECT trade_id, bracket_id, bracket_title, direction, 
               entry_price, shares, clob_token_id, quantity
        FROM trades 
        WHERE status = 'open'
    """).fetchall()
    
    conn.close()
    return [dict(r) for r in rows]


def insert_missing_position(token_id: str, market_name: str, size: float, avg_price: float):
    """Insert a missing position into the DB."""
    import uuid
    
    conn = sqlite3.connect('data/live_trading.db')
    
    trade_id = str(uuid.uuid4())
    
    # Determine direction from outcome (NO tokens)
    direction = "BUY_NO"  # Assume NO for weather bets
    
    conn.execute("""
        INSERT INTO trades (
            trade_id, market_id, bracket_id, bracket_title, direction,
            entry_price, quantity, shares, timestamp, status,
            clob_token_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
    """, (
        trade_id,
        "unknown",  # market_id
        f"chain_sync_{token_id[:8]}",  # bracket_id
        market_name,
        direction,
        avg_price,
        size * avg_price,  # quantity (USD cost)
        size,
        datetime.utcnow().isoformat(),
        token_id,
    ))
    
    conn.commit()
    conn.close()
    
    print(f"  ✅ Inserted: {market_name[:50]}... | {size:.2f} shares @ ${avg_price:.4f}")
    return trade_id


def main():
    print("="*60)
    print("CHAIN VS DB POSITION SYNC")
    print("="*60)
    
    # Get wallet
    wallet = get_wallet_address()
    print(f"\nWallet: {wallet}")
    
    # Get chain positions
    print("\nFetching chain positions...")
    chain_data = get_chain_positions(wallet)
    
    if not chain_data:
        print("Could not fetch chain positions from any endpoint.")
        print("\nFalling back to manual comparison with DB...")
    else:
        print(f"Raw response type: {type(chain_data)}")
        print(f"Raw response (first 500 chars): {str(chain_data)[:500]}")
    
    # Get DB positions
    print("\n" + "-"*60)
    db_positions = get_db_positions()
    print(f"\nDB has {len(db_positions)} open positions:")
    
    total_db_exposure = 0
    for p in db_positions:
        shares = p['shares'] or 0
        price = p['entry_price'] or 0
        cost = shares * price
        total_db_exposure += cost
        print(f"  {p['bracket_title'][:50]}...")
        print(f"    Shares: {shares:.2f} | Entry: ${price:.4f} | Cost: ${cost:.2f}")
    
    print(f"\nTotal DB exposure: ${total_db_exposure:.2f}")
    
    # Summary comparison
    print("\n" + "="*60)
    print("COMPARISON SUMMARY")
    print("="*60)
    print(f"\nPolymarket UI shows: 11 positions, $54.58 exposure")
    print(f"Database shows: {len(db_positions)} positions, ${total_db_exposure:.2f} exposure")
    print(f"Discrepancy: {11 - len(db_positions)} positions, ${54.58 - total_db_exposure:.2f}")


if __name__ == "__main__":
    main()
