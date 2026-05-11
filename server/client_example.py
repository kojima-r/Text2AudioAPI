"""Example client for the gateway. Saves the generated audio to a WAV file."""

import argparse
import base64
import json
import os
import sys
import urllib.request


def _b64_of(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/v1/audio/generations")
    parser.add_argument(
        "--model",
        default="stable-audio-open",
        help="audiox | audiox-maf | audiox-maf-mmdit | stable-audio-open",
    )
    parser.add_argument("--prompt", default="The sound of a hammer hitting a wooden surface.")
    parser.add_argument("--negative-prompt", default="Low quality.")
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--steps", type=int, default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", default="output.wav")

    # AudioX-only conditioning inputs.
    parser.add_argument("--video", help="Path to a video file used as video_prompt (AudioX).")
    parser.add_argument("--audio", help="Path to an audio file used as audio_prompt (AudioX).")
    parser.add_argument(
        "--return-merged-video",
        action="store_true",
        help="Ask AudioX to mux the input video with the generated audio (saved as <output>.mp4).",
    )
    args = parser.parse_args()

    payload = {
        "model": args.model,
        "prompt": args.prompt,
        "duration": args.duration,
        "seed": args.seed,
    }
    if args.steps is not None:
        payload["steps"] = args.steps

    if args.model.startswith("stable-audio"):
        payload["negative_prompt"] = args.negative_prompt
    else:
        if args.video:
            payload["video_prompt"] = _b64_of(args.video)
            payload["video_format"] = os.path.splitext(args.video)[1].lstrip(".") or "mp4"
        if args.audio:
            payload["audio_prompt"] = _b64_of(args.audio)
            payload["audio_format"] = os.path.splitext(args.audio)[1].lstrip(".") or "wav"
        if args.return_merged_video:
            payload["return_merged_video"] = True

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        args.url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=1800) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    if "audio_base64" not in body:
        print("error:", body, file=sys.stderr)
        sys.exit(1)

    with open(args.output, "wb") as f:
        f.write(base64.b64decode(body["audio_base64"]))
    print(
        f"saved {args.output} "
        f"(model={body.get('model')}, sample_rate={body.get('sample_rate')}, "
        f"duration={body.get('duration')})"
    )

    if body.get("video_base64"):
        ext = body.get("video_format") or "mp4"
        out_video = f"{os.path.splitext(args.output)[0]}.{ext}"
        with open(out_video, "wb") as f:
            f.write(base64.b64decode(body["video_base64"]))
        print(f"saved {out_video} (merged video)")


if __name__ == "__main__":
    main()
