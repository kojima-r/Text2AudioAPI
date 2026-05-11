"""Public-facing gateway that routes by the JSON `model` field to backends."""

import os
from typing import Any, Dict

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


AUDIOX_URL = os.environ.get("AUDIOX_URL", "http://127.0.0.1:8001")
STABLEAUDIO_URL = os.environ.get("STABLEAUDIO_URL", "http://127.0.0.1:8002")
TIMEOUT = float(os.environ.get("GATEWAY_TIMEOUT", "1800"))

MODEL_ROUTES: Dict[str, str] = {
    "audiox": AUDIOX_URL,
    "audiox-maf": AUDIOX_URL,
    "audiox-maf-mmdit": AUDIOX_URL,
    "stable-audio-open": STABLEAUDIO_URL,
}

BACKEND_NAMES: Dict[str, str] = {
    "audiox": "audiox",
    "audiox-maf": "audiox",
    "audiox-maf-mmdit": "audiox",
    "stable-audio-open": "stableaudio",
}

app = FastAPI(title="Text2Audio Gateway")


def route_for(model: str) -> str:
    if model not in MODEL_ROUTES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown model '{model}'. Valid: {list(MODEL_ROUTES)}",
        )
    return MODEL_ROUTES[model]


@app.get("/health")
async def health():
    out: Dict[str, Any] = {"status": "ok", "backends": {}}
    async with httpx.AsyncClient(timeout=10.0) as client:
        for name, url in [("audiox", AUDIOX_URL), ("stableaudio", STABLEAUDIO_URL)]:
            try:
                r = await client.get(f"{url}/health")
                out["backends"][name] = {"url": url, **r.json()}
            except Exception as exc:
                out["backends"][name] = {"url": url, "status": "error", "error": str(exc)}
    return out


@app.get("/v1/models")
async def list_models():
    return {
        "data": [
            {"id": model_id, "backend": BACKEND_NAMES[model_id]}
            for model_id in MODEL_ROUTES
        ]
    }


@app.post("/v1/audio/generations")
async def generate(req: Request):
    try:
        body = await req.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be valid JSON.")

    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object.")

    model = body.get("model")
    if not model:
        raise HTTPException(status_code=400, detail="Missing 'model' field.")

    backend_url = route_for(model)

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        try:
            r = await client.post(f"{backend_url}/v1/audio/generations", json=body)
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Backend unreachable at {backend_url}: {exc}",
            )

    try:
        payload = r.json()
    except ValueError:
        payload = {"error": r.text}

    return JSONResponse(content=payload, status_code=r.status_code)


if __name__ == "__main__":
    host = os.environ.get("GATEWAY_HOST", "0.0.0.0")
    port = int(os.environ.get("GATEWAY_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
