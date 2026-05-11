"""Streamlit client for the Text2Audio gateway.

Run with:
    streamlit run streamlit_app.py
"""

import base64
import json
import os
import time

import httpx
import streamlit as st


DEFAULT_GATEWAY = os.environ.get("GATEWAY_URL", "http://127.0.0.1:8000")

AUDIOX_MODELS = ("audiox", "audiox-maf", "audiox-maf-mmdit")
STABLEAUDIO_MODELS = ("stable-audio-open",)
ALL_MODELS = AUDIOX_MODELS + STABLEAUDIO_MODELS


st.set_page_config(page_title="Text2Audio Playground", page_icon="🔊", layout="wide")
st.title("🔊 Text2Audio Playground")
st.caption("Gateway client for AudioX / Stable Audio Open")


# ---- Sidebar: connection + health ------------------------------------------------
with st.sidebar:
    st.header("Connection")
    gateway_url = st.text_input("Gateway URL", value=DEFAULT_GATEWAY)
    timeout = st.number_input("Request timeout (sec)", min_value=30, max_value=7200, value=1800, step=30)

    if st.button("🩺 Check health"):
        try:
            r = httpx.get(f"{gateway_url.rstrip('/')}/health", timeout=10.0)
            st.json(r.json())
        except Exception as exc:
            st.error(f"Health check failed: {exc}")

    if st.button("📋 List models"):
        try:
            r = httpx.get(f"{gateway_url.rstrip('/')}/v1/models", timeout=10.0)
            st.json(r.json())
        except Exception as exc:
            st.error(f"List failed: {exc}")


# ---- Main form -------------------------------------------------------------------
model = st.selectbox("Model", ALL_MODELS, index=ALL_MODELS.index("stable-audio-open"))
is_audiox = model in AUDIOX_MODELS

col_main, col_params = st.columns([2, 1])

with col_main:
    if is_audiox:
        prompt = st.text_area(
            "Text prompt", value="Generate music for the video", height=100
        )
    else:
        prompt = st.text_area(
            "Text prompt", value="The sound of a hammer hitting a wooden surface.", height=100
        )

    if not is_audiox:
        negative_prompt = st.text_input("Negative prompt", value="Low quality.")
    else:
        negative_prompt = None

    if is_audiox:
        st.subheader("Optional conditioning (AudioX)")
        video_file = st.file_uploader(
            "Video prompt (mp4 / mov / webm ...)",
            type=["mp4", "mov", "webm", "mkv", "avi"],
            help="If provided, used as the V2M / multimodal video conditioning input.",
        )
        audio_file = st.file_uploader(
            "Audio prompt (wav / mp3 / flac ...)",
            type=["wav", "mp3", "flac", "ogg", "m4a"],
            help="If provided, used as the audio conditioning input.",
        )
        return_merged_video = st.checkbox(
            "Return merged video (input video + generated audio, mp4)",
            value=False,
            disabled=video_file is None,
        )
    else:
        video_file = None
        audio_file = None
        return_merged_video = False

with col_params:
    st.subheader("Parameters")
    duration = st.slider("Duration (sec)", min_value=1.0, max_value=30.0, value=10.0, step=0.5)
    if is_audiox:
        steps = st.slider("Diffusion steps", min_value=10, max_value=400, value=250, step=10)
    else:
        steps = st.slider("Diffusion steps", min_value=10, max_value=400, value=200, step=10)
    seed = st.number_input("Seed", value=0, step=1)
    use_seed = st.checkbox("Use fixed seed", value=True)

    if is_audiox:
        cfg_scale = st.slider("cfg_scale", min_value=1.0, max_value=15.0, value=7.0, step=0.5)
        sigma_min = st.number_input("sigma_min", value=0.3, step=0.05, format="%.2f")
        sigma_max = st.number_input("sigma_max", value=500.0, step=10.0)
        sampler_type = st.selectbox(
            "sampler_type",
            ["dpmpp-3m-sde", "dpmpp-2m-sde", "k-heun", "k-lms", "k-dpmpp-2s-ancestral"],
            index=0,
        )
    else:
        num_waveforms = st.slider("num_waveforms_per_prompt", min_value=1, max_value=8, value=3)


# ---- Build payload ---------------------------------------------------------------
def build_payload() -> dict:
    payload: dict = {
        "model": model,
        "prompt": prompt,
        "duration": float(duration),
        "steps": int(steps),
    }
    if use_seed:
        payload["seed"] = int(seed)

    if is_audiox:
        payload["cfg_scale"] = float(cfg_scale)
        payload["sigma_min"] = float(sigma_min)
        payload["sigma_max"] = float(sigma_max)
        payload["sampler_type"] = sampler_type

        if video_file is not None:
            payload["video_prompt"] = base64.b64encode(video_file.getvalue()).decode("ascii")
            payload["video_format"] = os.path.splitext(video_file.name)[1].lstrip(".") or "mp4"
        if audio_file is not None:
            payload["audio_prompt"] = base64.b64encode(audio_file.getvalue()).decode("ascii")
            payload["audio_format"] = os.path.splitext(audio_file.name)[1].lstrip(".") or "wav"
        if return_merged_video:
            payload["return_merged_video"] = True
    else:
        payload["negative_prompt"] = negative_prompt
        payload["num_waveforms_per_prompt"] = int(num_waveforms)

    return payload


# ---- Generate --------------------------------------------------------------------
if st.button("▶️ Generate", type="primary"):
    payload = build_payload()
    endpoint = f"{gateway_url.rstrip('/')}/v1/audio/generations"

    with st.expander("Request payload (truncated)"):
        preview = {
            k: (f"<base64 {len(v)} bytes>" if isinstance(v, str) and k.endswith("_prompt") and len(v) > 200 else v)
            for k, v in payload.items()
        }
        st.code(json.dumps(preview, indent=2, ensure_ascii=False), language="json")

    progress = st.progress(0, text="Sending request...")
    t0 = time.time()
    try:
        with httpx.Client(timeout=float(timeout)) as client:
            r = client.post(endpoint, json=payload)
        elapsed = time.time() - t0
        progress.progress(100, text=f"Received in {elapsed:.1f}s")
    except Exception as exc:
        progress.empty()
        st.error(f"Request failed: {exc}")
        st.stop()

    if r.status_code != 200:
        st.error(f"Backend returned {r.status_code}")
        try:
            st.json(r.json())
        except Exception:
            st.code(r.text)
        st.stop()

    body = r.json()
    if "audio_base64" not in body:
        st.error("No audio in response")
        st.json(body)
        st.stop()

    audio_bytes = base64.b64decode(body["audio_base64"])
    sample_rate = body.get("sample_rate")
    backend = body.get("backend", "?")

    st.success(
        f"Generated {body.get('duration')}s of audio with {model} "
        f"(backend={backend}, sample_rate={sample_rate}, took {elapsed:.1f}s)"
    )
    st.audio(audio_bytes, format="audio/wav")
    st.download_button(
        "⬇️ Download WAV",
        data=audio_bytes,
        file_name=f"{model}_{int(time.time())}.wav",
        mime="audio/wav",
    )

    if body.get("video_base64"):
        video_bytes = base64.b64decode(body["video_base64"])
        ext = body.get("video_format") or "mp4"
        st.subheader("Merged video (input video + generated audio)")
        st.video(video_bytes)
        st.download_button(
            f"⬇️ Download {ext.upper()}",
            data=video_bytes,
            file_name=f"{model}_{int(time.time())}.{ext}",
            mime=f"video/{ext}",
        )
