import os
import uuid
import logging
from contextlib import asynccontextmanager

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Optional

from .mt5_service import MT5Service
from .claude_service import ClaudeService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

mt5 = MT5Service()
claude = ClaudeService(mt5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    mt5.disconnect()


app = FastAPI(title="MT5 Claude Bridge", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic models ---

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None

class TradeRequest(BaseModel):
    symbol: str
    type: str = Field(pattern="^(BUY|SELL)$")
    volume: float = Field(gt=0)
    sl: Optional[float] = 0.0
    tp: Optional[float] = 0.0
    comment: Optional[str] = "Claude"

class CloseRequest(BaseModel):
    ticket: int


# --- API routes ---

@app.get("/api/health")
def health():
    return {"status": "ok", "mt5_connected": mt5.connected}

@app.get("/api/account")
def get_account():
    data = mt5.get_account_info()
    if not data:
        raise HTTPException(status_code=503, detail="MT5 not connected")
    return data

@app.get("/api/positions")
def get_positions():
    return mt5.get_positions()

@app.get("/api/market/{symbol}")
def get_market(symbol: str, timeframe: str = "H1", bars: int = 50):
    tick = mt5.get_symbol_info(symbol)
    if not tick:
        raise HTTPException(status_code=404, detail=f"Symbol {symbol} not found")
    ohlcv = mt5.get_ohlcv(symbol, timeframe, min(bars, 200))
    return {"symbol": symbol, "tick": tick, "ohlcv": ohlcv}

@app.post("/api/chat")
def chat(req: ChatRequest):
    session_id = req.session_id or str(uuid.uuid4())
    try:
        reply = claude.chat(session_id, req.message)
    except Exception as e:
        logger.exception("Claude error")
        raise HTTPException(status_code=500, detail=str(e))
    return {"reply": reply, "session_id": session_id}

@app.delete("/api/chat/{session_id}")
def clear_chat(session_id: str):
    claude.clear_session(session_id)
    return {"cleared": True}

@app.post("/api/analyze/{symbol}")
def analyze(symbol: str, timeframe: str = "H1"):
    session_id = f"analyze_{symbol}_{uuid.uuid4().hex[:8]}"
    prompt = (
        f"Проанализируй текущую ситуацию на {symbol} ({timeframe}). "
        "Укажи тренд, ключевые уровни поддержки/сопротивления и торговую рекомендацию с уровнями входа, SL и TP."
    )
    result = claude.chat(session_id, prompt)
    return {"symbol": symbol, "timeframe": timeframe, "analysis": result}

@app.post("/api/trade")
def place_trade(req: TradeRequest):
    result = mt5.place_order(req.symbol, req.type, req.volume, req.sl or 0.0, req.tp or 0.0, req.comment or "Claude")
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result

@app.post("/api/close")
def close_trade(req: CloseRequest):
    result = mt5.close_position(req.ticket)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


# --- Serve Android PWA client ---
client_dir = os.path.join(os.path.dirname(__file__), "..", "..", "client")
if os.path.isdir(client_dir):
    app.mount("/app", StaticFiles(directory=client_dir, html=True), name="client")

    @app.get("/")
    def root():
        return FileResponse(os.path.join(client_dir, "index.html"))
