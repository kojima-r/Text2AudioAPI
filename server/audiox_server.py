"""AudioX local FastAPI server. Run with the `AudioX` conda environment."""

import base64
import io
import os
import tempfile
from typing import Optional

import torch
import torchaudio
import uvicorn
from einops import rearrange
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from audiox import get_pretrained_model
from audiox.data.utils import (
    encode_video_with_synchformer,
    load_and_process_audio,
    merge_video_audio,
    read_video,
)
from audiox.inference.generation import generate_diffusion_cond


AUDIOX_MODEL_MAP = {
    "audiox": "HKUSTAudio/AudioX",
    "audiox-maf": "HKUSTAudio/AudioX-MAF",
    "audiox-maf-mmdit": "HKUSTAudio/AudioX-MAF-MMDiT",
}

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
_MODEL_CACHE: dict = {}

app = FastAPI(title="AudioX Local Server")


def get_model(model_id: str):
    if model_id not in AUDIOX_MODEL_MAP:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown AudioX model '{model_id}'. Valid: {list(AUDIOX_MODEL_MAP)}",
        )
    if model_id not in _MODEL_CACHE:
        full_name = AUDIOX_MODEL_MAP[model_id]
        model, model_config = get_pretrained_model(full_name)
        model = model.to(DEVICE)
        _MODEL_CACHE[model_id] = (model, model_config, full_name)
    return _MODEL_CACHE[model_id]


class GenerationRequest(BaseModel):
    model: str
    prompt: str = "Generate music for the video"
    duration: float = 10.0
    steps: int = 250
    cfg_scale: float = 7.0
    sigma_min: float = 0.3
    sigma_max: float = 500.0
    sampler_type: str = "dpmpp-3m-sde"
    seed: Optional[int] = None

    # Video conditioning. Provide one of: base64 payload or a server-side path.
    video_prompt: Optional[str] = None  # base64-encoded video bytes
    video_format: str = "mp4"           # file extension hint when decoding base64
    video_path: Optional[str] = None    # path on the server filesystem

    # Audio conditioning. Same convention as video.
    audio_prompt: Optional[str] = None  # base64-encoded audio bytes
    audio_format: str = "wav"
    audio_path: Optional[str] = None

    # Whether to also return the input video muxed with the generated audio.
    return_merged_video: bool = False


class GenerationResponse(BaseModel):
    model: str
    backend: str = "audiox"
    sample_rate: int
    duration: float
    audio_base64: str
    format: str = "wav"
    video_base64: Optional[str] = None
    video_format: Optional[str] = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "backend": "audiox",
        "device": DEVICE,
        "loaded_models": list(_MODEL_CACHE.keys()),
        "available_models": list(AUDIOX_MODEL_MAP.keys()),
    }


def _materialize(b64: Optional[str], path: Optional[str], suffix: str):
    """Return a (path, owns_temp) tuple. Caller must unlink owns_temp paths."""
    if b64:
        tmp = tempfile.NamedTemporaryFile(suffix=f".{suffix}", delete=False)
        try:
            tmp.write(base64.b64decode(b64))
        finally:
            tmp.close()
        return tmp.name, True
    if path:
        if not os.path.exists(path):
            raise HTTPException(status_code=400, detail=f"File not found: {path}")
        return path, False
    return None, False


@app.post("/v1/audio/generations", response_model=GenerationResponse)
def generate(req: GenerationRequest):
    model, model_config, full_name = get_model(req.model)
    sample_rate = model_config["sample_rate"]
    sample_size = model_config["sample_size"]
    target_fps = model_config["video_fps"]
    seconds_start = 0
    seconds_total = int(req.duration)

    if req.seed is not None:
        torch.manual_seed(req.seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(req.seed)

    video_path, owns_video = _materialize(req.video_prompt, req.video_path, req.video_format)
    audio_path, owns_audio = _materialize(req.audio_prompt, req.audio_path, req.audio_format)
    temp_audio_out: Optional[str] = None

    try:
        if video_path is not None:
            video_tensors = read_video(
                video_path,
                seek_time=seconds_start,
                duration=seconds_total,
                target_fps=target_fps,
            )
            if "MAF" in full_name:
                sync_features = encode_video_with_synchformer(
                    video_path, full_name, seconds_start, seconds_total, DEVICE
                )
            else:
                sync_features = torch.zeros(1, 240, 768).to(DEVICE)
        else:
            video_tensors = torch.zeros((seconds_total * target_fps, 3, 224, 224))
            sync_features = torch.zeros(1, 240, 768).to(DEVICE)

        if audio_path is not None:
            audio_tensor = load_and_process_audio(
                audio_path, sample_rate, seconds_start, seconds_total
            )
        else:
            audio_tensor = torch.zeros((2, int(sample_rate * seconds_total)))

        conditioning = [{
            "video_prompt": {
                "video_tensors": video_tensors.unsqueeze(0),
                "video_sync_frames": sync_features,
            },
            "text_prompt": req.prompt,
            "audio_prompt": audio_tensor.unsqueeze(0),
            "seconds_start": seconds_start,
            "seconds_total": seconds_total,
        }]

        output = generate_diffusion_cond(
            model,
            steps=req.steps,
            cfg_scale=req.cfg_scale,
            conditioning=conditioning,
            sample_size=sample_size,
            sigma_min=req.sigma_min,
            sigma_max=req.sigma_max,
            sampler_type=req.sampler_type,
            device=DEVICE,
        )

        output = rearrange(output, "b d n -> d (b n)")
        output = (
            output.to(torch.float32)
            .div(torch.max(torch.abs(output)))
            .clamp(-1, 1)
            .mul(32767)
            .to(torch.int16)
            .cpu()
        )

        buf = io.BytesIO()
        torchaudio.save(buf, output, sample_rate, format="wav")
        audio_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        video_b64: Optional[str] = None
        video_format_out: Optional[str] = None
        if req.return_merged_video and video_path is not None:
            wav_tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            wav_tmp.write(buf.getvalue())
            wav_tmp.close()
            temp_audio_out = wav_tmp.name
            mp4_tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
            mp4_tmp.close()
            try:
                merge_video_audio(
                    video_path, temp_audio_out, mp4_tmp.name, seconds_start, seconds_total
                )
                with open(mp4_tmp.name, "rb") as f:
                    video_b64 = base64.b64encode(f.read()).decode("ascii")
                video_format_out = "mp4"
            finally:
                if os.path.exists(mp4_tmp.name):
                    os.unlink(mp4_tmp.name)

        return GenerationResponse(
            model=req.model,
            sample_rate=sample_rate,
            duration=float(seconds_total),
            audio_base64=audio_b64,
            video_base64=video_b64,
            video_format=video_format_out,
        )
    finally:
        if owns_video and video_path and os.path.exists(video_path):
            os.unlink(video_path)
        if owns_audio and audio_path and os.path.exists(audio_path):
            os.unlink(audio_path)
        if temp_audio_out and os.path.exists(temp_audio_out):
            os.unlink(temp_audio_out)


if __name__ == "__main__":
    host = os.environ.get("AUDIOX_HOST", "127.0.0.1")
    port = int(os.environ.get("AUDIOX_PORT", "8001"))

    preload = os.environ.get("AUDIOX_PRELOAD", "audiox-maf")
    if preload:
        for name in preload.split(","):
            name = name.strip()
            if name:
                print(f"[audiox] preloading model '{name}'...", flush=True)
                get_model(name)

    uvicorn.run(app, host=host, port=port)
