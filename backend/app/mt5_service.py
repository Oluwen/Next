import os
import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from metaapi_cloud_sdk import MetaApi
    METAAPI_AVAILABLE = True
except ImportError:
    METAAPI_AVAILABLE = False
    logger.warning("metaapi-cloud-sdk not installed — demo mode")


class MT5Service:
    def __init__(self):
        self.connected = False
        self._api = None
        self._conn = None

    async def init(self):
        if not METAAPI_AVAILABLE:
            return
        token = os.getenv("METAAPI_TOKEN")
        account_id = os.getenv("METAAPI_ACCOUNT_ID")
        if not token or not account_id:
            logger.warning("METAAPI_TOKEN / METAAPI_ACCOUNT_ID not set")
            return
        try:
            self._api = MetaApi(token)
            account = await self._api.metatrader_account_api.get_account(account_id)
            if account.state not in ("DEPLOYED", "DEPLOYING"):
                await account.deploy()
            await account.wait_connected()
            self._conn = account.get_rpc_connection()
            await self._conn.connect()
            await self._conn.wait_synchronized()
            self.connected = True
            logger.info("MetaAPI connected")
        except Exception as e:
            logger.error("MetaAPI init failed: %s", e)

    async def get_account_info(self) -> Optional[dict]:
        if not self.connected:
            return self._demo_account()
        try:
            info = await self._conn.get_account_information()
            balance = info.get("balance", 0)
            equity = info.get("equity", 0)
            return {
                "login": info.get("login"),
                "balance": balance,
                "equity": equity,
                "margin": info.get("margin"),
                "free_margin": info.get("freeMargin"),
                "profit": round(equity - balance, 2),
                "currency": info.get("currency"),
                "leverage": info.get("leverage"),
                "server": info.get("broker", ""),
                "name": info.get("name", ""),
            }
        except Exception as e:
            logger.error("get_account_info: %s", e)
            return None

    async def get_positions(self) -> list:
        if not self.connected:
            return self._demo_positions()
        try:
            positions = await self._conn.get_positions()
            return [
                {
                    "ticket": p.get("id"),
                    "symbol": p.get("symbol"),
                    "type": p.get("type", "").replace("POSITION_TYPE_", ""),
                    "volume": p.get("volume"),
                    "open_price": p.get("openPrice"),
                    "current_price": p.get("currentPrice"),
                    "sl": p.get("stopLoss"),
                    "tp": p.get("takeProfit"),
                    "profit": p.get("profit"),
                    "swap": p.get("swap"),
                    "comment": p.get("comment", ""),
                }
                for p in positions
            ]
        except Exception as e:
            logger.error("get_positions: %s", e)
            return []

    async def get_symbol_info(self, symbol: str) -> Optional[dict]:
        if not self.connected:
            return self._demo_tick(symbol)
        try:
            price = await self._conn.get_symbol_price(symbol)
            spec = await self._conn.get_symbol_specification(symbol)
            return {
                "symbol": symbol,
                "bid": price.get("bid"),
                "ask": price.get("ask"),
                "spread": spec.get("spread"),
                "digits": spec.get("digits"),
                "description": spec.get("description", symbol),
            }
        except Exception as e:
            logger.error("get_symbol_info %s: %s", symbol, e)
            return None

    async def place_order(self, symbol: str, order_type: str, volume: float,
                          sl: float = 0.0, tp: float = 0.0, comment: str = "Claude") -> dict:
        if not self.connected:
            return {"error": "MT5 not connected"}
        try:
            opts = {"comment": comment}
            if order_type == "BUY":
                result = await self._conn.create_market_buy_order(
                    symbol, volume, sl or None, tp or None, opts
                )
            else:
                result = await self._conn.create_market_sell_order(
                    symbol, volume, sl or None, tp or None, opts
                )
            return {
                "ticket": result.get("orderId"),
                "price": result.get("openPrice"),
                "volume": volume,
            }
        except Exception as e:
            return {"error": str(e)}

    async def close_position(self, ticket: str) -> dict:
        if not self.connected:
            return {"error": "MT5 not connected"}
        try:
            result = await self._conn.close_position(str(ticket))
            return {"success": True, "ticket": result.get("orderId")}
        except Exception as e:
            return {"error": str(e)}

    async def disconnect(self):
        try:
            if self._conn:
                await self._conn.close()
            if self._api:
                self._api.close()
        except Exception:
            pass

    # --- demo stubs ---
    def _demo_account(self):
        return {
            "login": 99999999, "balance": 10000.0, "equity": 10250.0,
            "margin": 500.0, "free_margin": 9750.0, "profit": 250.0,
            "currency": "USD", "leverage": 100, "server": "Demo", "name": "Demo Account",
        }

    def _demo_positions(self):
        return [{
            "ticket": "1001", "symbol": "EURUSD", "type": "BUY",
            "volume": 0.1, "open_price": 1.08500, "current_price": 1.08750,
            "sl": 1.08000, "tp": 1.09500, "profit": 25.0, "swap": -0.5, "comment": "demo",
        }]

    def _demo_tick(self, symbol):
        prices = {"EURUSD": (1.08740, 1.08742), "XAUUSD": (2320.50, 2320.70)}
        bid, ask = prices.get(symbol, (1.0, 1.0002))
        return {"symbol": symbol, "bid": bid, "ask": ask, "spread": 2, "digits": 5, "description": symbol}
