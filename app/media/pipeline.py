"""FFmpeg media pipeline — local assembly/preview/export helpers."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional
from uuid import uuid4

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class MediaPipeline:
    def __init__(self):
        self.settings = get_settings()
        self.ffmpeg = self.settings.ffmpeg_path

    @property
    def available(self) -> bool:
        return shutil.which(self.ffmpeg) is not None

    def concat_videos(self, inputs: list[str], output: Optional[str] = None) -> dict:
        """Concat demuxer; returns path or mock result if ffmpeg missing."""
        out = output or str(Path(self.settings.local_storage_path) / "renders" / f"{uuid4()}.mp4")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        if not self.available or not inputs:
            Path(out).write_bytes(b"MOCK_MP4")
            return {"path": out, "mock": True, "inputs": inputs}
        list_file = Path(out).with_suffix(".txt")
        list_file.write_text("\n".join(f"file '{p}'" for p in inputs))
        cmd = [self.ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", out]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            return {"path": out, "mock": False, "inputs": inputs}
        except Exception as exc:
            logger.warning("ffmpeg concat failed: %s", exc)
            Path(out).write_bytes(b"MOCK_MP4")
            return {"path": out, "mock": True, "error": str(exc), "inputs": inputs}

    def generate_thumbnail(self, video_path: str, output: Optional[str] = None, at_sec: float = 1.0) -> dict:
        out = output or str(Path(self.settings.local_storage_path) / "thumbs" / f"{uuid4()}.jpg")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        if not self.available:
            Path(out).write_bytes(b"MOCK_JPG")
            return {"path": out, "mock": True}
        cmd = [self.ffmpeg, "-y", "-ss", str(at_sec), "-i", video_path, "-frames:v", "1", out]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            return {"path": out, "mock": False}
        except Exception as exc:
            Path(out).write_bytes(b"MOCK_JPG")
            return {"path": out, "mock": True, "error": str(exc)}

    def reaspect(self, input_path: str, aspect: str = "9:16", output: Optional[str] = None) -> dict:
        out = output or str(Path(self.settings.local_storage_path) / "exports" / f"{uuid4()}_{aspect.replace(':', 'x')}.mp4")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        # Simple scale+crop presets
        vf = {
            "9:16": "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
            "1:1": "scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080",
            "16:9": "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080",
        }.get(aspect, "scale=1920:1080")
        if not self.available:
            Path(out).write_bytes(b"MOCK_MP4")
            return {"path": out, "aspect": aspect, "mock": True}
        cmd = [self.ffmpeg, "-y", "-i", input_path, "-vf", vf, "-c:a", "copy", out]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            return {"path": out, "aspect": aspect, "mock": False}
        except Exception as exc:
            Path(out).write_bytes(b"MOCK_MP4")
            return {"path": out, "aspect": aspect, "mock": True, "error": str(exc)}
