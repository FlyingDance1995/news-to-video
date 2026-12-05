from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

_API_BASE = "https://api.ai33.pro"
_POLL_INTERVAL = 3.0   # seconds between status checks
_POLL_TIMEOUT = 300.0  # max seconds to wait for a task


class AI33ProTTSService:
    """TTS service backed by api.ai33.pro v3 (async task + polling)."""

    def __init__(
        self,
        api_key: str,
        voice_id: str,
        ffprobe_bin: str,
        ffmpeg_bin: str,
    ) -> None:
        self._api_key = api_key
        self._voice_id = voice_id
        self._ffprobe_bin = ffprobe_bin
        self._ffmpeg_bin = ffmpeg_bin
        self._headers = {"xi-api-key": api_key}

    # ------------------------------------------------------------------
    # Public interface (matches ElevenLabsService)
    # ------------------------------------------------------------------

    def synthesize_line(
        self,
        text: str,
        output_mp3: Path,
        voice_id: str | None = None,
        model_id: str = "eleven_turbo_v2_5",   # ignored — AI33 handles internally
        voice_settings: dict[str, Any] | None = None,
    ) -> None:
        effective_voice = voice_id or self._voice_id
        if not effective_voice:
            raise ValueError("AI33Pro: voice_id is required (set it in the brand config or .env)")

        logger.info(
            "[ai33pro] Synthesizing line (voice=%s, chars=%d)",
            effective_voice,
            len(text),
        )

        # 1. Submit TTS task
        task_id = self._submit(text, effective_voice)

        # 2. Poll until done
        audio_url = self._poll(task_id)

        # 3. Download audio to output_mp3
        output_mp3.parent.mkdir(parents=True, exist_ok=True)
        self._download(audio_url, output_mp3)
        logger.info("[ai33pro] Line synthesized → %s", output_mp3)

    def get_duration_seconds(self, audio_file: Path) -> float:
        import subprocess

        cmd = [
            self._ffprobe_bin,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_file),
        ]
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return max(0.0, float(result.stdout.strip() or 0.0))

    def concat_mp3(self, inputs: list[Path], output_file: Path) -> None:
        import subprocess

        if not inputs:
            raise ValueError("Cannot concatenate zero audio files")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        concat_file = output_file.parent / "concat.txt"
        concat_lines = [f"file '{p.resolve()}'" for p in inputs]
        concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        cmd = [
            self._ffmpeg_bin, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_file),
            "-c:a", "libmp3lame", "-q:a", "2",
            str(output_file),
        ]
        subprocess.run(cmd, check=True, capture_output=True)

    def create_silence_mp3(self, duration_seconds: float, output_file: Path) -> None:
        import subprocess

        if duration_seconds <= 0:
            raise ValueError("Silence duration must be positive")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            self._ffmpeg_bin, "-y",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", f"{duration_seconds:.3f}",
            "-c:a", "libmp3lame", "-q:a", "2",
            str(output_file),
        ]
        subprocess.run(cmd, check=True, capture_output=True)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _submit(self, text: str, voice_id: str) -> str:
        url = f"{_API_BASE}/v3/text-to-speech"
        data = {
            "text": text,
            "voice_id": voice_id,
            "speed": "1",
            "with_transcript": "false",
        }
        resp = requests.post(url, headers=self._headers, data=data, timeout=30)
        if not resp.ok:
            raise RuntimeError(
                f"AI33Pro TTS submit failed ({resp.status_code}): {resp.text[:300]}"
            )
        body = resp.json()
        task_id = body.get("task_id") or body.get("id")
        if not task_id:
            raise RuntimeError(f"AI33Pro TTS: no task_id in response: {body}")
        logger.info("[ai33pro] Task submitted: task_id=%s", task_id)
        return str(task_id)

    def _poll(self, task_id: str) -> str:
        url = f"{_API_BASE}/v1/task/{task_id}"
        deadline = time.monotonic() + _POLL_TIMEOUT
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            resp = requests.get(url, headers=self._headers, timeout=15)
            if not resp.ok:
                logger.warning("[ai33pro] Poll attempt %d failed (%s)", attempt, resp.status_code)
                time.sleep(_POLL_INTERVAL)
                continue

            task = resp.json()
            status = task.get("status", "")
            logger.info("[ai33pro] Poll #%d status=%s", attempt, status)

            if status == "done":
                audio_url = self._extract_audio_url(task)
                if not audio_url:
                    raise RuntimeError(f"AI33Pro task done but no audio_url found: {task}")
                return audio_url

            if status == "error":
                msg = task.get("error_message") or task.get("message") or str(task)
                raise RuntimeError(f"AI33Pro TTS task failed: {msg}")

            time.sleep(_POLL_INTERVAL)

        raise TimeoutError(
            f"AI33Pro TTS task {task_id} did not finish within {_POLL_TIMEOUT}s"
        )

    @staticmethod
    def _extract_audio_url(task: dict[str, Any]) -> str | None:
        """Extract audio URL from completed task — mirrors ai33 MCP _extract_asset_urls."""
        meta = task.get("metadata") or {}
        for key in ("audio_url", "replacement_audio_url", "output_uri"):
            url = meta.get(key)
            if url:
                return url
        if task.get("output_uri"):
            return task["output_uri"]
        return None

    def _download(self, url: str, dest: Path) -> None:
        logger.info("[ai33pro] Downloading audio from %s", url)
        with requests.get(url, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            with dest.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
