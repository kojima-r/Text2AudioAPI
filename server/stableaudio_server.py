"""Stable Audio local FastAPI server. Run with the `audio` conda environment."""

import base64
import io
import os
from typing import Optional

import soundfile as sf
import torch
import uvicorn
from diffusers import StableAudioPipeline
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


STABLEAUDIO_MODEL_MAP = {
    "stable-audio-open": "stabilityai/stable-audio-open-1.0",
}

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
DTYPE = torch.float16 if torch.cuda.is_available() else torch.float32

_PIPE = None  # tuple[str, StableAudioPipeline]

app = FastAPI(title="StableAudio Local Server")


def get_pipe(model_id: str):
    global _PIPE
    if model_id not in STABLEAUDIO_MODEL_MAP:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown StableAudio model '{model_id}'. Valid: {list(STABLEAUDIO_MODEL_MAP)}",
        )
    if _PIPE is None or _PIPE[0] != model_id:
        full_name = STABLEAUDIO_MODEL_MAP[model_id]
        pipe = StableAudioPipeline.from_pretrained(full_name, torch_dtype=DTYPE)
        pipe = pipe.to(DEVICE)
        _PIPE = (model_id, pipe)
    return _PIPE[1]


class GenerationRequest(BaseModel):
    model: str
    prompt: str
    negative_prompt: Optional[str] = "Low quality."
    duration: float = 10.0
    steps: int = 200
    num_waveforms_per_prompt: int = 3
    seed: Optional[int] = None


class GenerationResponse(BaseModel):
    model: str
    backend: str = "stableaudio"
    sample_rate: int
    duration: float
    audio_base64: str
    format: str = "wav"


@app.get("/health")
def health():
    return {
        "status": "ok",
        "backend": "stableaudio",
        "device": DEVICE,
        "loaded_model": _PIPE[0] if _PIPE else None,
        "available_models": list(STABLEAUDIO_MODEL_MAP.keys()),
    }


@app.post("/v1/audio/generations", response_model=GenerationResponse)
def generate(req: GenerationRequest):
    pipe = get_pipe(req.model)

    if req.seed is not None:
        generator = torch.Generator(DEVICE).manual_seed(req.seed)
    else:
        generator = None

    audio = pipe(
        req.prompt,
        negative_prompt=req.negative_prompt,
        num_inference_steps=req.steps,
        audio_end_in_s=req.duration,
        num_waveforms_per_prompt=req.num_waveforms_per_prompt,
        generator=generator,
    ).audios

    sample_rate = int(pipe.vae.sampling_rate)
    output = audio[0].T.float().cpu().numpy()

    buf = io.BytesIO()
    sf.write(buf, output, sample_rate, format="WAV")
    audio_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    return GenerationResponse(
        model=req.model,
        sample_rate=sample_rate,
        duration=float(req.duration),
        audio_base64=audio_b64,
    )


if __name__ == "__main__":
    host = os.environ.get("STABLEAUDIO_HOST", "127.0.0.1")
    port = int(os.environ.get("STABLEAUDIO_PORT", "8002"))

    preload = os.environ.get("STABLEAUDIO_PRELOAD", "stable-audio-open")
    if preload:
        print(f"[stableaudio] preloading model '{preload}'...", flush=True)
        get_pipe(preload)

    uvicorn.run(app, host=host, port=port)
