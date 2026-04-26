import os
import json
import logging
from typing import Any

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert trading assistant integrated with MetaTrader 5 (MT5).
You have real-time access to the user's trading account: balances, open positions, and market prices.

Your capabilities:
- Analyze market conditions using price data and technical context
- Review open positions and assess risk
- Provide clear trading recommendations with entry/exit levels
- Explain market dynamics in simple terms

Rules:
- Always mention stop-loss levels in recommendations
- Never guarantee profits — trading involves risk
- Be concise and actionable
- Respond in the same language the user writes in (Russian or English)
"""

TOOLS = [
    {
        "name": "get_account_info",
        "description": "Get the user's MT5 account: balance, equity, margin, profit",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_positions",
        "description": "Get all currently open trading positions with profit/loss",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_market_data",
        "description": "Get current bid/ask price for a trading symbol",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Trading symbol, e.g. EURUSD, XAUUSD, BTCUSD, USDJPY",
                },
            },
            "required": ["symbol"],
        },
    },
]


class ClaudeService:
    def __init__(self, mt5_service):
        self.mt5 = mt5_service
        self.client = anthropic.AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        self.sessions: dict[str, list] = {}

    async def _run_tool(self, name: str, inputs: dict) -> Any:
        if name == "get_account_info":
            return await self.mt5.get_account_info()
        if name == "get_positions":
            return await self.mt5.get_positions()
        if name == "get_market_data":
            symbol = inputs.get("symbol", "EURUSD")
            return await self.mt5.get_symbol_info(symbol)
        return {"error": f"Unknown tool: {name}"}

    async def chat(self, session_id: str, user_message: str) -> str:
        history = self.sessions.setdefault(session_id, [])
        history.append({"role": "user", "content": user_message})
        messages = list(history)

        while True:
            response = await self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            )

            if response.stop_reason == "tool_use":
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        result = await self._run_tool(block.name, block.input)
                        logger.debug("Tool %s → %s", block.name, result)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                        })
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})
            else:
                text = next(
                    (b.text for b in response.content if hasattr(b, "text")), ""
                )
                history.append({"role": "assistant", "content": text})
                if len(history) > 40:
                    self.sessions[session_id] = history[-40:]
                return text

    def clear_session(self, session_id: str):
        self.sessions.pop(session_id, None)
