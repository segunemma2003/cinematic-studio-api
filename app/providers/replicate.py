"""Replicate adapter — real image/video generation via api.replicate.com."""

from __future__ import annotations

import time

import httpx

from app.core.config import get_settings
from app.providers.base import ImageResult

_API_BASE = "https://api.replicate.com/v1"


class ReplicateError(RuntimeError):
    pass


def _headers(key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
    }


def _run_model(model: str, key: str, payload: dict, *, timeout: float, poll_timeout: float) -> dict:
    """Create a prediction via the official-models shorthand endpoint and wait for it to finish."""
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(
            f"{_API_BASE}/models/{model}/predictions",
            headers=_headers(key),
            json={"input": payload},
        )
        if resp.status_code >= 400:
            raise ReplicateError(f"replicate create prediction failed ({resp.status_code}): {resp.text[:500]}")
        pred = resp.json()

        deadline = time.monotonic() + poll_timeout
        while pred.get("status") in ("starting", "processing"):
            if time.monotonic() > deadline:
                raise ReplicateError(f"replicate prediction {pred.get('id')} timed out after {poll_timeout}s")
            time.sleep(2)
            poll = client.get(f"{_API_BASE}/predictions/{pred['id']}", headers=_headers(key))
            poll.raise_for_status()
            pred = poll.json()

        if pred.get("status") != "succeeded":
            err = pred.get("error") or pred.get("status")
            raise ReplicateError(f"replicate prediction failed: {err}")
        return pred


def _first_output_url(pred: dict) -> str:
    output = pred.get("output")
    if isinstance(output, list) and output:
        return output[0]
    if isinstance(output, str):
        return output
    raise ReplicateError(f"replicate returned no usable output: {output!r}")


def _aspect_ratio(width: int, height: int) -> str:
    candidates = ["1:1", "16:9", "9:16", "4:3", "3:4", "21:9", "9:21", "3:2", "2:3", "5:4", "4:5"]
    target = width / height if height else 1.0
    best = min(candidates, key=lambda c: abs((int(c.split(":")[0]) / int(c.split(":")[1])) - target))
    return best


class ReplicateImageProvider:
    name = "replicate-image"

    def generate_image(self, prompt: str, *, width: int = 1280, height: int = 720) -> ImageResult:
        settings = get_settings()
        key = (settings.replicate_api_token or "").strip()
        if not key:
            raise RuntimeError("REPLICATE_API_TOKEN is not set")
        model = settings.replicate_image_model or "black-forest-labs/flux-schnell"
        pred = _run_model(
            model,
            key,
            {
                "prompt": prompt,
                "aspect_ratio": _aspect_ratio(width, height),
                "output_format": "png",
                "num_outputs": 1,
            },
            timeout=90.0,
            poll_timeout=90.0,
        )
        url = _first_output_url(pred)
        with httpx.Client(timeout=60.0) as client:
            img_resp = client.get(url)
            img_resp.raise_for_status()
            data = img_resp.content
        return ImageResult(
            data=data,
            mime_type=img_resp.headers.get("content-type", "image/png"),
            width=width,
            height=height,
            provider_id=pred.get("id"),
            model=model,
        )


class ReplicateVideoProvider:
    name = "replicate-video"

    def generate_preview(self, prompt: str, *, width: int = 640, height: int = 360) -> ImageResult:
        settings = get_settings()
        key = (settings.replicate_api_token or "").strip()
        if not key:
            raise RuntimeError("REPLICATE_API_TOKEN is not set")
        model = settings.replicate_video_model or "minimax/video-01"
        pred = _run_model(
            model,
            key,
            {"prompt": prompt},
            timeout=90.0,
            poll_timeout=300.0,
        )
        url = _first_output_url(pred)
        with httpx.Client(timeout=120.0) as client:
            vid_resp = client.get(url)
            vid_resp.raise_for_status()
            data = vid_resp.content
        return ImageResult(
            data=data,
            mime_type=vid_resp.headers.get("content-type", "video/mp4"),
            width=width,
            height=height,
            provider_id=pred.get("id"),
            model=model,
        )
