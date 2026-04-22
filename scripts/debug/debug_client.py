"""Debug client setup."""
from py_clob_client.client import ClobClient
import inspect

print('ClobClient init signature:')
sig = inspect.signature(ClobClient.__init__)
for name, param in sig.parameters.items():
    default = param.default if param.default != inspect.Parameter.empty else "required"
    print(f'  {name}: {default}')

print('\nClobClient attributes:')
attrs = [a for a in dir(ClobClient) if not a.startswith('_')]
print(attrs[:20])

# Check our initialization
from src.execution.polymarket_client import PolymarketClient
client = PolymarketClient()

print(f'\nOur client funder: {getattr(client.client, "funder", "N/A")}')
print(f'Our client signature_type: {getattr(client.client, "signature_type", "N/A")}')
print(f'Our client chain_id: {getattr(client.client, "chain_id", "N/A")}')

# Check if we have proxy mode
print(f'Mode: {getattr(client.client, "mode", "N/A")}')
