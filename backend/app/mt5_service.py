import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False
    logger.warning("MetaTrader5 package not available — running in demo mode")

TIMEFRAME_MAP = {
    "M1": 1, "M5": 5, "M15": 15, "M30": 30,
    "H1": 16385, "H4": 16388, "D1": 16408,
}


class MT5Service:
    def __init__(self):
        self.connected = False
        self._init()

    def _init(self):
        if not MT5_AVAILABLE:
            return

        login = os.getenv("MT5_LOGIN", "")
        password = os.getenv("MT5_PASSWORD", "")
        server = os.getenv("MT5_SERVER", "")
        path = os.getenv("MT5_PATH", "")

        kwargs = {}
        if path:
            kwargs["path"] = path

        if not mt5.initialize(**kwargs):
            logger.error("MT5 initialize failed: %s", mt5.last_error())
            return

        if login and password and server:
            if not mt5.login(int(login), password=password, server=server):
                logger.error("MT5 login failed: %s", mt5.last_error())
                return

        self.connected = mt5.account_info() is not None
        if self.connected:
            info = mt5.account_info()
            logger.info("MT5 connected: account %s, server %s", info.login, info.server)

    def get_account_info(self) -> Optional[dict]:
        if not MT5_AVAILABLE or not self.connected:
            return self._demo_account()
        info = mt5.account_info()
        if not info:
            return None
        return {
            "login": info.login,
            "balance": info.balance,
            "equity": info.equity,
            "margin": info.margin,
            "free_margin": info.margin_free,
            "profit": info.profit,
            "currency": info.currency,
            "leverage": info.leverage,
            "server": info.server,
            "name": info.name,
        }

    def get_positions(self) -> list:
        if not MT5_AVAILABLE or not self.connected:
            return self._demo_positions()
        positions = mt5.positions_get()
        if positions is None:
            return []
        return [
            {
                "ticket": p.ticket,
                "symbol": p.symbol,
                "type": "BUY" if p.type == 0 else "SELL",
                "volume": p.volume,
                "open_price": p.price_open,
                "current_price": p.price_current,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "swap": p.swap,
                "comment": p.comment,
            }
            for p in positions
        ]

    def get_symbol_info(self, symbol: str) -> Optional[dict]:
        if not MT5_AVAILABLE or not self.connected:
            return self._demo_tick(symbol)
        tick = mt5.symbol_info_tick(symbol)
        info = mt5.symbol_info(symbol)
        if not tick or not info:
            return None
        return {
            "symbol": symbol,
            "bid": tick.bid,
            "ask": tick.ask,
            "spread": round((tick.ask - tick.bid) / info.point),
            "digits": info.digits,
            "description": info.description,
        }

    def get_ohlcv(self, symbol: str, timeframe_key: str = "H1", count: int = 50) -> list:
        if not MT5_AVAILABLE or not self.connected:
            return []
        tf = TIMEFRAME_MAP.get(timeframe_key, TIMEFRAME_MAP["H1"])
        rates = mt5.copy_rates_from_pos(symbol, tf, 0, count)
        if rates is None:
            return []
        return [
            {
                "time": int(r["time"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": int(r["tick_volume"]),
            }
            for r in rates
        ]

    def place_order(self, symbol: str, order_type: str, volume: float,
                    sl: float = 0.0, tp: float = 0.0, comment: str = "Claude") -> dict:
        if not MT5_AVAILABLE or not self.connected:
            return {"error": "MT5 not connected"}
        tick = mt5.symbol_info_tick(symbol)
        if not tick:
            return {"error": f"Symbol {symbol} not found"}

        price = tick.ask if order_type == "BUY" else tick.bid
        mt5_type = mt5.ORDER_TYPE_BUY if order_type == "BUY" else mt5.ORDER_TYPE_SELL

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,
            "type": mt5_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": 20260426,
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(request)
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            return {"error": result.comment, "retcode": result.retcode}
        return {"ticket": result.order, "price": result.price, "volume": result.volume}

    def close_position(self, ticket: int) -> dict:
        if not MT5_AVAILABLE or not self.connected:
            return {"error": "MT5 not connected"}
        positions = mt5.positions_get(ticket=ticket)
        if not positions:
            return {"error": "Position not found"}
        pos = positions[0]
        close_type = mt5.ORDER_TYPE_SELL if pos.type == 0 else mt5.ORDER_TYPE_BUY
        tick = mt5.symbol_info_tick(pos.symbol)
        price = tick.bid if pos.type == 0 else tick.ask
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": pos.symbol,
            "volume": pos.volume,
            "type": close_type,
            "position": ticket,
            "price": price,
            "deviation": 20,
            "magic": 20260426,
            "comment": "Closed by Claude",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(request)
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            return {"error": result.comment}
        return {"success": True, "ticket": result.order}

    def disconnect(self):
        if MT5_AVAILABLE:
            mt5.shutdown()

    # --- demo stubs for development without MT5 ---
    def _demo_account(self):
        return {
            "login": 99999999,
            "balance": 10000.0,
            "equity": 10250.0,
            "margin": 500.0,
            "free_margin": 9750.0,
            "profit": 250.0,
            "currency": "USD",
            "leverage": 100,
            "server": "Demo",
            "name": "Demo Account",
        }

    def _demo_positions(self):
        return [
            {
                "ticket": 1001,
                "symbol": "EURUSD",
                "type": "BUY",
                "volume": 0.1,
                "open_price": 1.08500,
                "current_price": 1.08750,
                "sl": 1.08000,
                "tp": 1.09500,
                "profit": 25.0,
                "swap": -0.5,
                "comment": "demo",
            }
        ]

    def _demo_tick(self, symbol: str):
        prices = {"EURUSD": (1.08740, 1.08742), "XAUUSD": (2320.50, 2320.70)}
        bid, ask = prices.get(symbol, (1.0, 1.0002))
        return {"symbol": symbol, "bid": bid, "ask": ask, "spread": 2, "digits": 5, "description": symbol}
