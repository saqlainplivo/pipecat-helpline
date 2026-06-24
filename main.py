from __future__ import annotations
import os
import json
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
import plivo
from fastapi import FastAPI, WebSocket, Request, HTTPException
from fastapi.responses import PlainTextResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from loguru import logger
from starlette.websockets import WebSocketState

from config import get_config
from pipeline import run_pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_config()
    os.makedirs(cfg.log_dir, exist_ok=True)
    logger.info(f"Helpline bot starting — STT={cfg.stt_provider} LLM={cfg.llm_provider} TTS={cfg.tts_provider}")
    yield
    logger.info("Helpline bot shutting down")


app = FastAPI(title="Plivo Multilingual Helpline", lifespan=lifespan)


# ── Health ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "pipecat-helpline"}


# ── Plivo answer XML (shared by inbound + outbound) ────────────────────────

@app.api_route("/plivo/answer", methods=["GET", "POST"])
async def plivo_answer(request: Request):
    """Called by Plivo when any call (inbound or outbound) is answered."""
    params = {}
    if request.method == "POST":
        form = await request.form()
        params.update(form)
    params.update(request.query_params)

    call_uuid = params.get("CallUUID", "unknown")
    caller = params.get("From", "unknown")
    logger.info(f"Answer: call={call_uuid} from={caller}")

    # Build WSS URL from the request host so it works on any deployment
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "localhost:8000")
    proto = request.headers.get("x-forwarded-proto", "http")
    ws_scheme = "wss" if proto == "https" else "ws"
    ws_url = f"{ws_scheme}://{host}/ws"

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Stream bidirectional="true" keepCallAlive="true" contentType="audio/x-mulaw;rate=8000">{ws_url}</Stream>
</Response>"""
    logger.info(f"Returning Stream XML with ws_url={ws_url}")
    return PlainTextResponse(content=xml, media_type="application/xml")


@app.post("/plivo/hangup")
async def plivo_hangup(request: Request):
    params = await request.form()
    call_uuid = params.get("CallUUID", "unknown")
    reason = params.get("HangupCauseName", params.get("HangupCause", "unknown"))
    logger.info(f"Hangup call={call_uuid} reason={reason}")
    return PlainTextResponse("OK")


# ── Outbound call trigger ───────────────────────────────────────────────────

class OutboundCallRequest(BaseModel):
    to: str
    from_number: Optional[str] = None


@app.post("/call/outbound")
async def trigger_outbound_call(body: OutboundCallRequest, request: Request):
    cfg = get_config()
    from_number = body.from_number or cfg.plivo_from_number
    if not from_number:
        raise HTTPException(status_code=400, detail="No from_number provided and PLIVO_FROM_NUMBER not set in .env")

    # Use the configured public URL (bot_ws_url → derive https base)
    public_base = cfg.bot_ws_url.replace("wss://", "https://").replace("ws://", "http://").rstrip("/ws").rstrip("/")
    answer_url = f"{public_base}/plivo/answer"
    hangup_url = f"{public_base}/plivo/hangup"

    try:
        client = plivo.RestClient(cfg.plivo_auth_id, cfg.plivo_auth_token)
        response = client.calls.create(
            from_=from_number,
            to_=body.to,
            answer_url=answer_url,
            answer_method="POST",
            hangup_url=hangup_url,
            hangup_method="POST",
        )
        logger.info(f"Outbound call initiated to {body.to}: {response}")
        return JSONResponse({"status": "dialing", "to": body.to, "request_uuid": str(response)})
    except Exception as exc:
        logger.error(f"Outbound call failed: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# ── WebSocket pipeline ──────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    logger.info(f"WebSocket from {websocket.client} — subprotocols={websocket.scope.get('subprotocols')}")
    await websocket.accept()
    logger.info("WebSocket accepted")
    cfg = get_config()
    try:
        await run_pipeline(websocket, cfg)
    except Exception as exc:
        logger.exception(f"Pipeline error: {exc}")
    finally:
        logger.info("WebSocket handler finished")
        if websocket.client_state != WebSocketState.DISCONNECTED:
            await websocket.close()


# ── Status ─────────────────────────────────────────────────────────────────

@app.get("/status")
async def status():
    cfg = get_config()
    return {
        "status": "ok",
        "llm_provider": cfg.llm_provider,
        "stt_provider": cfg.stt_provider,
        "tts_provider": cfg.tts_provider,
    }


# ── Call logs ───────────────────────────────────────────────────────────────

@app.get("/logs")
async def get_logs():
    cfg = get_config()
    log_file = os.path.join(cfg.log_dir, "calls.jsonl")
    if not os.path.exists(log_file):
        return JSONResponse([])
    entries = []
    with open(log_file) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return JSONResponse(list(reversed(entries[-50:])))


# ── Static UI ───────────────────────────────────────────────────────────────

app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static"), html=True), name="static")


if __name__ == "__main__":
    cfg = get_config()
    uvicorn.run("main:app", host="0.0.0.0", port=cfg.port, reload=False)
