"""Chain-based portfolio tracker - no DB, just on-chain + API data.

Gets positions and P&L directly from:
1. CLOB API trade history (entry prices)
2. On-chain token balances (current positions)
3. Order book (current prices)
"""

import asyncio
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from dotenv import load_dotenv
from loguru import logger

load_dotenv()


@dataclass
class Position:
    """A position with cost basis and current value."""
    token_id: str
    market_id: str
    outcome: str  # 'Yes' or 'No'
    shares: float
    avg_entry_price: float
    cost_basis: float  # shares × avg_entry_price
    current_price: float
    current_value: float  # shares × current_price
    unrealized_pnl: float  # current_value - cost_basis
    pnl_pct: float


@dataclass
class ClosedPosition:
    """A closed/resolved position."""
    token_id: str
    market_id: str
    outcome: str
    shares: float
    entry_price: float
    exit_price: float
    realized_pnl: float


@dataclass 
class PortfolioSummary:
    """Full portfolio summary."""
    total_cost_basis: float
    total_current_value: float
    total_unrealized_pnl: float
    total_realized_pnl: float
    usdc_balance: float
    positions: List[Position]
    closed_positions: List[ClosedPosition]
    last_updated: datetime


class ChainPortfolio:
    """Portfolio tracker using chain + API data only."""

    def __init__(self):
        """Initialize with CLOB client and web3."""
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import ApiCreds
        from web3 import Web3
        from eth_account import Account

        pk = os.getenv('POLYGON_PRIVATE_KEY')
        host = os.getenv('CLOB_HOST', 'https://clob.polymarket.com')
        api_key = os.getenv('CLOB_API_KEY')
        api_secret = os.getenv('CLOB_API_SECRET')
        api_passphrase = os.getenv('CLOB_API_PASSPHRASE')
        rpc_url = os.getenv('RPC_URL', 'https://polygon-rpc.com')
        
        # Signature type and funder address (proxy wallet)
        sig_type = int(os.getenv('POLY_SIGNATURE_TYPE', '0'))
        funder = os.getenv('POLY_FUNDER_ADDRESS')

        if not pk:
            raise ValueError("POLYGON_PRIVATE_KEY required")

        # Derive EOA address
        if not pk.startswith('0x'):
            pk = '0x' + pk
        eoa = Account.from_key(pk).address
        
        # The wallet that holds funds: proxy (funder) if set, else EOA
        self.wallet_address = funder if funder else eoa
        logger.info(f"Portfolio wallet: {self.wallet_address}")

        # Initialize CLOB client
        self.client = ClobClient(
            host=host,
            key=pk,
            chain_id=137,
            signature_type=sig_type,
            funder=funder,
        )

        # Set API credentials
        if api_key and api_secret and api_passphrase:
            creds = ApiCreds(
                api_key=api_key,
                api_secret=api_secret,
                api_passphrase=api_passphrase,
            )
            self.client.set_api_creds(creds)

        # Initialize Web3 for direct chain queries
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        
        # Contract addresses
        self.CTF_ADDRESS = '0x4D97DCd97eC945f40cF65F87097ACe5EA0476045'
        self.USDC_ADDRESS = '0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174'
        
        # Initialize contracts
        ctf_abi = [
            {
                'inputs': [
                    {'name': 'account', 'type': 'address'},
                    {'name': 'id', 'type': 'uint256'}
                ],
                'name': 'balanceOf',
                'outputs': [{'name': '', 'type': 'uint256'}],
                'stateMutability': 'view',
                'type': 'function'
            }
        ]
        usdc_abi = [
            {
                'inputs': [{'name': 'account', 'type': 'address'}],
                'name': 'balanceOf',
                'outputs': [{'name': '', 'type': 'uint256'}],
                'type': 'function'
            }
        ]
        
        self.ctf_contract = self.w3.eth.contract(
            address=self.w3.to_checksum_address(self.CTF_ADDRESS), 
            abi=ctf_abi
        )
        self.usdc_contract = self.w3.eth.contract(
            address=self.w3.to_checksum_address(self.USDC_ADDRESS),
            abi=usdc_abi
        )

    def get_all_trades(self) -> List[Dict]:
        """Get all trade history from CLOB API."""
        try:
            trades = self.client.get_trades()
            return trades if trades else []
        except Exception as e:
            logger.error(f"Failed to get trades: {e}")
            return []

    def _lookup_market_title(self, condition_id: str) -> str:
        """Look up market title from condition_id using the CLOB API.
        
        Caches results to avoid repeated API calls.
        """
        if not hasattr(self, '_market_cache'):
            self._market_cache = {}
        
        if condition_id in self._market_cache:
            return self._market_cache[condition_id]
        
        try:
            # Try to get market info from CLOB API
            market_info = self.client.get_market(condition_id)
            if market_info and isinstance(market_info, dict):
                title = market_info.get('question', '')
                self._market_cache[condition_id] = title
                return title
        except Exception as e:
            logger.debug(f"Failed to lookup market {condition_id}: {e}")
        
        return ""

    def _extract_market_short_name(self, condition_id: str) -> str:
        """Extract short market name (City + Date + Temp) from market title.
        
        Returns something like "NYC Feb 17 28-29F"
        """
        import re
        
        title = self._lookup_market_title(condition_id)
        if not title:
            return "Unknown"
        
        # City name mappings
        city_map = {
            "New York City": "NYC",
            "Buenos Aires": "BA", 
            "Los Angeles": "LA",
        }
        
        # Extract city
        city_match = re.search(r'temperature in (.+?) be ', title)
        city = city_match.group(1).strip() if city_match else "Unknown"
        city = city_map.get(city, city)
        
        # Extract date
        date_match = re.search(r'on (February|January|March) (\d+)', title)
        if date_match:
            month = date_match.group(1)[:3]
            day = date_match.group(2)
            date_str = f"{month} {day}"
        else:
            date_str = ""
        
        # Extract temp range
        temp_match = re.search(r'(between )?(-?\d+(?:-\d+)?)[°]?([FC])', title)
        if temp_match:
            temp = f"{temp_match.group(2)}{temp_match.group(3)}"
        else:
            # Handle "X or below" / "X or higher" formats
            temp_match = re.search(r'be (-?\d+)[°]?([FC]) or (below|higher)', title)
            if temp_match:
                temp = f"{temp_match.group(1)}{temp_match.group(2)}{'<' if temp_match.group(3) == 'below' else '>'}"
            else:
                temp = ""
        
        return f"{city} {date_str} {temp}".strip()

    def _calculate_cost_basis(self, trades: List[Dict]) -> Dict[str, Dict]:
        """Calculate cost basis for each token from trade history.
        
        Uses FIFO for sells, weighted average for buys.
        
        Returns:
            Dict of asset_id -> {
                'shares': float,
                'cost_basis': float,
                'avg_price': float,
                'market': str,
                'outcome': str,
                'realized_pnl': float,
            }
        """
        positions = defaultdict(lambda: {
            'shares': 0.0,
            'cost_basis': 0.0,
            'market': '',
            'outcome': '',
            'realized_pnl': 0.0,
            'trades': [],
        })

        # Sort trades by time
        sorted_trades = sorted(trades, key=lambda t: int(t.get('match_time', 0)))

        for trade in sorted_trades:
            asset_id = trade.get('asset_id')
            if not asset_id:
                continue

            side = trade.get('side', '').upper()
            size = float(trade.get('size', 0))
            price = float(trade.get('price', 0))
            market = trade.get('market', '')
            outcome = trade.get('outcome', '')

            pos = positions[asset_id]
            pos['market'] = market
            pos['outcome'] = outcome

            if side == 'BUY':
                # Add to position
                cost = size * price
                pos['cost_basis'] += cost
                pos['shares'] += size
                pos['trades'].append({'side': 'BUY', 'size': size, 'price': price})

            elif side == 'SELL':
                # Reduce position, realize P&L
                if pos['shares'] > 0:
                    avg_entry = pos['cost_basis'] / pos['shares']
                    pnl = size * (price - avg_entry)
                    pos['realized_pnl'] += pnl
                    
                    # Reduce cost basis proportionally
                    reduction_ratio = min(size / pos['shares'], 1.0)
                    pos['cost_basis'] *= (1 - reduction_ratio)
                    pos['shares'] = max(0, pos['shares'] - size)
                    pos['trades'].append({'side': 'SELL', 'size': size, 'price': price})

        # Calculate avg price for remaining shares
        for asset_id, pos in positions.items():
            if pos['shares'] > 0:
                pos['avg_price'] = pos['cost_basis'] / pos['shares']
            else:
                pos['avg_price'] = 0.0

        return dict(positions)

    async def get_token_balance(self, token_id: str) -> float:
        """Get on-chain token balance via direct Web3 call."""
        try:
            loop = asyncio.get_event_loop()
            balance = await loop.run_in_executor(
                None,
                lambda: self.ctf_contract.functions.balanceOf(
                    self.wallet_address, 
                    int(token_id)
                ).call()
            )
            return float(balance) / 1e6
        except Exception as e:
            logger.debug(f"Failed to get balance for {token_id}: {e}")
            return 0.0

    async def get_usdc_balance(self) -> float:
        """Get USDC balance via direct Web3 call."""
        try:
            loop = asyncio.get_event_loop()
            balance = await loop.run_in_executor(
                None,
                lambda: self.usdc_contract.functions.balanceOf(
                    self.wallet_address
                ).call()
            )
            return float(balance) / 1e6
        except Exception as e:
            logger.error(f"Failed to get USDC balance: {e}")
            return 0.0

    async def get_current_price(self, token_id: str) -> Optional[float]:
        """Get current mid price for token from order book."""
        try:
            loop = asyncio.get_event_loop()
            book = await loop.run_in_executor(
                None,
                lambda: self.client.get_order_book(token_id)
            )

            bids = book.bids or []
            asks = book.asks or []

            best_bid = max((float(b.price) for b in bids), default=None) if bids else None
            best_ask = min((float(a.price) for a in asks), default=None) if asks else None

            if best_bid and best_ask:
                return (best_bid + best_ask) / 2
            elif best_bid:
                return best_bid
            elif best_ask:
                return best_ask
            return None

        except Exception as e:
            logger.debug(f"Failed to get price for {token_id}: {e}")
            return None

    def _get_resolution_price(self, condition_id: str, token_id: str) -> Optional[float]:
        """Check if market is resolved and get resolution price (1.0 or 0.0).
        
        Returns:
            1.0 if token won, 0.0 if token lost, None if not resolved
        """
        try:
            market_info = self.client.get_market(condition_id)
            if not market_info or not isinstance(market_info, dict):
                return None
            
            # Check if market is closed
            if not market_info.get('closed', False):
                return None  # Market not resolved yet
            
            # Find the token in the market's token list
            tokens = market_info.get('tokens', [])
            for token in tokens:
                if token.get('token_id') == token_id:
                    if token.get('winner', False):
                        return 1.0  # Winner - worth $1
                    else:
                        return 0.0  # Loser - worth $0
            
            return None
        except Exception as e:
            logger.debug(f"Failed to check resolution for {condition_id}: {e}")
            return None

    async def get_portfolio(self) -> PortfolioSummary:
        """Get full portfolio from chain + API.
        
        1. Fetch all trades from API
        2. Calculate cost basis per token
        3. Get current chain balances (only for calculated positive positions)
        4. Get current prices
        5. Calculate P&L
        """
        # Get trade history and calculate cost basis
        trades = self.get_all_trades()
        logger.info(f"Fetched {len(trades)} trades from API")

        cost_basis_data = self._calculate_cost_basis(trades)

        # Filter to only assets with calculated positive balance (likely open positions)
        potential_positions = {
            asset_id: data 
            for asset_id, data in cost_basis_data.items() 
            if data['shares'] > 0.01
        }
        logger.info(f"Checking {len(potential_positions)} potential open positions")

        # Get current balances and prices
        positions = []
        closed_positions = []
        total_realized_pnl = 0.0

        # Track realized P&L from all assets
        for asset_id, data in cost_basis_data.items():
            total_realized_pnl += data['realized_pnl']

        # Only query chain for potential positions (rate limit friendly)
        for asset_id, data in potential_positions.items():
            # Add small delay to avoid rate limits
            await asyncio.sleep(0.1)
            
            # Get current chain balance
            chain_balance = await self.get_token_balance(asset_id)

            # Skip if no current balance (resolved)
            if chain_balance < 0.01:
                if data['realized_pnl'] != 0 or data['shares'] > 0:
                    closed_positions.append(ClosedPosition(
                        token_id=asset_id,
                        market_id=data['market'],
                        outcome=data['outcome'],
                        shares=data['shares'],
                        entry_price=data['avg_price'],
                        exit_price=0.0,  # Unknown for resolved
                        realized_pnl=data['realized_pnl'],
                    ))
                continue

            # Get current price from order book
            current_price = await self.get_current_price(asset_id)
            if current_price is None:
                # Order book not available - check if market is resolved
                resolution_price = self._get_resolution_price(data['market'], asset_id)
                if resolution_price is not None:
                    current_price = resolution_price
                    logger.debug(f"Market resolved: {asset_id} -> ${resolution_price}")
                else:
                    current_price = data['avg_price']  # Fallback to entry only if not resolved

            # Calculate values
            # Use chain balance (source of truth), not calculated shares
            shares = chain_balance
            cost_basis = shares * data['avg_price']
            current_value = shares * current_price
            unrealized_pnl = current_value - cost_basis
            pnl_pct = (unrealized_pnl / cost_basis * 100) if cost_basis > 0 else 0.0

            positions.append(Position(
                token_id=asset_id,
                market_id=data['market'],
                outcome=data['outcome'],
                shares=shares,
                avg_entry_price=data['avg_price'],
                cost_basis=cost_basis,
                current_price=current_price,
                current_value=current_value,
                unrealized_pnl=unrealized_pnl,
                pnl_pct=pnl_pct,
            ))

        # Get USDC balance
        usdc = await self.get_usdc_balance()

        # Summary
        total_cost = sum(p.cost_basis for p in positions)
        total_value = sum(p.current_value for p in positions)
        total_unrealized = sum(p.unrealized_pnl for p in positions)

        return PortfolioSummary(
            total_cost_basis=total_cost,
            total_current_value=total_value,
            total_unrealized_pnl=total_unrealized,
            total_realized_pnl=total_realized_pnl,
            usdc_balance=usdc,
            positions=positions,
            closed_positions=closed_positions,
            last_updated=datetime.now(timezone.utc),
        )

    def format_report(self, summary: PortfolioSummary) -> str:
        """Format portfolio summary for Discord - matches alerts.py format."""
        if not summary.positions:
            return "**[CHART] No Open Positions**"
        
        lines = []
        lines.append("**[CHART] Open Positions (Chain Data)**")
        lines.append("```")
        lines.append("Market              | Side | Entry  | Current | Cost   | Value   | P&L")
        lines.append("--------------------|------|--------|---------|--------|---------|-------------")
        
        total_cost = 0
        total_value = 0
        
        for p in sorted(summary.positions, key=lambda x: -abs(x.unrealized_pnl)):
            # Use the new method to look up market name from condition_id
            market_name = self._extract_market_short_name(p.market_id)
            side = "NO" if "No" in p.outcome else "YES"
            
            entry = p.avg_entry_price
            current = p.current_price
            cost = p.cost_basis
            value = p.current_value
            pnl = p.unrealized_pnl
            pnl_pct = p.pnl_pct
            
            total_cost += cost
            total_value += value
            
            pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
            pnl_str += f" ({pnl_pct:+.0f}%)"
            
            lines.append(f"{market_name:<19} | {side:<4} | ${entry:.3f} | ${current:.3f}  | ${cost:<6.2f} | ${value:<7.2f} | {pnl_str}")
        
        lines.append("```")
        
        total_pnl = total_value - total_cost
        realized = summary.total_realized_pnl
        grand_total = total_pnl + realized
        
        lines.append(f"**Totals:** Cost ${total_cost:.2f} | Value ${total_value:.2f} | Unrealized {'+' if total_pnl >= 0 else ''}${total_pnl:.2f}")
        lines.append(f"**Realized:** ${realized:+.2f} | **Net P&L:** ${grand_total:+.2f}")
        lines.append(f"**USDC Balance:** ${summary.usdc_balance:.2f}")
        lines.append(f"*Updated: {summary.last_updated.strftime('%Y-%m-%d %H:%M UTC')}*")

        return "\n".join(lines)


async def main():
    """Run portfolio check."""
    import sys
    
    # Force UTF-8 output on Windows
    if sys.platform == 'win32':
        sys.stdout.reconfigure(encoding='utf-8')
    
    portfolio = ChainPortfolio()
    summary = await portfolio.get_portfolio()
    report = portfolio.format_report(summary)
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
