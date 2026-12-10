#!/usr/bin/env python3
"""
Clean Web Server for Multi-Voice ElevenLabs Script Generator.
Uses the exact same Python + NumPy + FFmpeg DSP engine as generate_voiceover.py.

Run locally:
    uvicorn web_app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, AsyncIterator

import numpy as np
from elevenlabs.client import ElevenLabs
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from generate_voiceover import (
    DEFAULT_CROSSFADE_MS,
    DEFAULT_LINE_GAP_MS,
    DEFAULT_MERGE_SAME_SPEAKER,
    DEFAULT_MIN_SILENCE_MS,
    DEFAULT_MODEL_ID,
    DEFAULT_SILENCE_DB,
    DEFAULT_SPEAKER_GAP_MS,
    DEFAULT_SPEED,
    DEFAULT_VOICE_ID,
    DEFAULT_VOICE_NAME,
    SAMPLE_RATE,
    ScriptLine,
    decode_and_speedup,
    ensure_ffmpeg,
    export_audio,
    extract_api_error,
    generate_line_audio,
    get_voice_settings_for_speed,
    merge_consecutive_speaker_lines,
    normalize_clips_by_speaker,
    parse_script_text,
    remove_silences_flawlessly,
    split_speed_factors,
    stitch_dialogue_clips,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMP_ROOT = Path(tempfile.gettempdir()) / "matoo_voice_studio"
JOBS_DIR = TEMP_ROOT / "jobs"
CACHE_ROOT = TEMP_ROOT / "cache"

JOB_TTL_SECONDS = 30 * 60       # Auto-delete generated exports after 30 minutes
CACHE_TTL_SECONDS = 30 * 60     # Auto-delete per-session temp cache after 30 minutes
MAX_SCRIPT_LINES = 120          # Safety cap per web request
MAX_CONCURRENT_TTS = 2          # Safe for ElevenLabs Free/Starter concurrency limits

app = FastAPI(
    title="Matoo Voice Studio",
    description="Multi-voice ElevenLabs generator with 1.2x pitch-preserved speed and flawless silence removal.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------
class VoicesRequest(BaseModel):
    api_key: str = Field(..., min_length=5)


class ParseRequest(BaseModel):
    script_text: str = Field(..., min_length=1)
    default_voice_id: str = Field(default=DEFAULT_VOICE_ID)
    default_speaker: str = Field(default=DEFAULT_VOICE_NAME)
    voice_catalog: dict[str, str] | None = Field(default=None)
    merge_same_speaker: bool = Field(default=DEFAULT_MERGE_SAME_SPEAKER)


class GenerateRequest(BaseModel):
    api_key: str = Field(..., min_length=5)
    script_text: str = Field(..., min_length=1)
    filename: str = Field(default="voiceover", max_length=80)
    model_id: str = Field(default=DEFAULT_MODEL_ID)
    default_voice_id: str = Field(default=DEFAULT_VOICE_ID)
    default_speaker: str = Field(default=DEFAULT_VOICE_NAME)
    voice_catalog: dict[str, str] | None = Field(default=None)
    merge_same_speaker: bool = Field(default=DEFAULT_MERGE_SAME_SPEAKER)
    speed: float = Field(default=DEFAULT_SPEED, ge=0.5, le=2.5)
    silence_db: float = Field(default=DEFAULT_SILENCE_DB, ge=-60.0, le=-15.0)
    min_silence_ms: float = Field(default=DEFAULT_MIN_SILENCE_MS, ge=40.0, le=500.0)
    line_gap_ms: float = Field(default=DEFAULT_LINE_GAP_MS, ge=0.0, le=1000.0)
    speaker_gap_ms: float = Field(default=DEFAULT_SPEAKER_GAP_MS, ge=0.0, le=500.0)
    crossfade_ms: float = Field(default=DEFAULT_CROSSFADE_MS, ge=0.0, le=40.0)
    use_cache: bool = Field(default=True)


# ---------------------------------------------------------------------------
# Temp Storage & Cleanup Helpers
# ---------------------------------------------------------------------------
def cleanup_expired_temp_files() -> None:
    """Remove expired temporary jobs and cache files to keep disk usage bounded."""
    now = time.time()

    if JOBS_DIR.exists():
        for item in JOBS_DIR.iterdir():
            try:
                if item.is_dir() and (now - item.stat().st_mtime) > JOB_TTL_SECONDS:
                    shutil.rmtree(item, ignore_errors=True)
            except OSError:
                pass

    if CACHE_ROOT.exists():
        for user_dir in CACHE_ROOT.iterdir():
            if not user_dir.is_dir():
                continue
            try:
                for f in user_dir.iterdir():
                    if f.is_file() and (now - f.stat().st_mtime) > CACHE_TTL_SECONDS:
                        f.unlink(missing_ok=True)
                if not any(user_dir.iterdir()):
                    user_dir.rmdir()
            except OSError:
                pass


def sanitize_filename(name: str) -> str:
    stem = Path(name).stem if name else "voiceover"
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return clean[:50] or "voiceover"


def sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def get_scoped_cache_dir(api_key: str) -> Path:
    """Isolate temporary clip cache per API key using a one-way hash (never stores key)."""
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    return CACHE_ROOT / key_hash


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=500, detail="Frontend files are missing.")
    return HTMLResponse(content=index_path.read_text(encoding="utf-8"))


@app.get("/api/health")
async def health() -> dict[str, Any]:
    ffmpeg_ok = bool(shutil.which("ffmpeg"))
    return {
        "status": "ok" if ffmpeg_ok else "degraded",
        "ffmpeg": ffmpeg_ok,
    }


@app.post("/api/parse")
async def parse_endpoint(req: ParseRequest) -> dict[str, Any]:
    try:
        raw_lines = parse_script_text(
            req.script_text,
            source_name="script.txt",
            default_voice_id=req.default_voice_id or DEFAULT_VOICE_ID,
            default_speaker=req.default_speaker or DEFAULT_VOICE_NAME,
            voice_catalog=req.voice_catalog,
        )
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "lines": [], "voices": []}

    lines = (
        merge_consecutive_speaker_lines(raw_lines)
        if req.merge_same_speaker
        else raw_lines
    )

    voices_map: dict[str, str] = {}
    for line in lines:
        voices_map[line.speaker] = line.voice_id

    return {
        "ok": True,
        "line_count": len(raw_lines),
        "block_count": len(lines),
        "char_count": sum(len(l.text) for l in lines),
        "voices": [
            {"speaker": spk, "voice_id": vid} for spk, vid in voices_map.items()
        ],
        "lines": [
            {
                "line_number": l.line_number,
                "speaker": l.speaker,
                "voice_id": l.voice_id,
                "text": l.text,
            }
            for l in lines
        ],
    }


@app.post("/api/voices")
async def voices_endpoint(req: VoicesRequest) -> dict[str, Any]:
    api_key = req.api_key.strip()

    def _fetch() -> list[dict[str, Any]]:
        client = ElevenLabs(api_key=api_key, timeout=20.0)
        raw_voices = client.voices.get_all().voices
        items: list[dict[str, Any]] = []
        for v in raw_voices:
            category = getattr(v, "category", "unknown") or "unknown"
            labels = getattr(v, "labels", None) or {}
            items.append(
                {
                    "name": v.name or "Unnamed",
                    "voice_id": v.voice_id,
                    "category": category,
                    "preview_url": getattr(v, "preview_url", None),
                    "accent": labels.get("accent") if isinstance(labels, dict) else None,
                    "gender": labels.get("gender") if isinstance(labels, dict) else None,
                }
            )
        # Put premade voices first for easy free-tier visibility, then alphabetical
        items.sort(key=lambda x: (0 if x["category"] == "premade" else 1, x["name"].lower()))
        return items

    try:
        voices = await asyncio.to_thread(_fetch)
        return {"ok": True, "voices": voices}
    except Exception as exc:  # noqa: BLE001
        status_code, clean_msg, _ = extract_api_error(exc)
        http_status = 401 if status_code == 401 else 400
        raise HTTPException(status_code=http_status, detail=clean_msg) from exc


@app.post("/api/generate")
async def generate_endpoint(req: GenerateRequest) -> StreamingResponse:
    cleanup_expired_temp_files()

    api_key = req.api_key.strip()

    try:
        ffmpeg_path = ensure_ffmpeg()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    try:
        raw_lines = parse_script_text(
            req.script_text,
            source_name="script.txt",
            default_voice_id=req.default_voice_id or DEFAULT_VOICE_ID,
            default_speaker=req.default_speaker or DEFAULT_VOICE_NAME,
            voice_catalog=req.voice_catalog,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if len(raw_lines) > MAX_SCRIPT_LINES:
        raise HTTPException(
            status_code=400,
            detail=f"Script has {len(raw_lines)} lines (web limit is {MAX_SCRIPT_LINES} lines per run).",
        )

    lines = (
        merge_consecutive_speaker_lines(raw_lines)
        if req.merge_same_speaker
        else raw_lines
    )
    native_speed, post_speed = split_speed_factors(req.speed)

    async def event_stream() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        cancel_event = threading.Event()

        def emit(event: str, payload: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, (event, payload))

        def run_pipeline() -> None:
            try:
                voices_map = {l.speaker: l.voice_id for l in lines}
                emit(
                    "status",
                    {
                        "stage": "starting",
                        "message": f"Parsed {len(lines)} lines across {len(voices_map)} voice(s). Generating audio...",
                        "total_lines": len(lines),
                        "voices": [
                            {"speaker": s, "voice_id": v} for s, v in voices_map.items()
                        ],
                    },
                )

                client = ElevenLabs(api_key=api_key, timeout=45.0)
                cache_dir = get_scoped_cache_dir(api_key)

                # Pre-fetch each unique voice's saved ElevenLabs settings once with native speed
                settings_cache = {}
                for vid in {l.voice_id for l in lines}:
                    if cancel_event.is_set():
                        return
                    get_voice_settings_for_speed(client, vid, native_speed, settings_cache)

                # Build per-block jobs with same-speaker context continuity
                job_inputs: list[tuple[int, ScriptLine, str | None, str | None]] = []
                for idx, line in enumerate(lines):
                    prev_text = (
                        lines[idx - 1].text
                        if idx > 0 and lines[idx - 1].voice_id == line.voice_id
                        else None
                    )
                    next_text = (
                        lines[idx + 1].text
                        if idx + 1 < len(lines)
                        and lines[idx + 1].voice_id == line.voice_id
                        else None
                    )
                    job_inputs.append((idx, line, prev_text, next_text))

                def process_one(
                    item: tuple[int, ScriptLine, str | None, str | None],
                ) -> dict[str, Any] | None:
                    if cancel_event.is_set():
                        return None
                    idx, line, prev_text, next_text = item
                    vs = settings_cache.get(f"{line.voice_id}:{native_speed:.3f}")
                    mp3_bytes, from_cache = generate_line_audio(
                        client=client,
                        line=line,
                        model_id=req.model_id,
                        cache_dir=cache_dir,
                        use_cache=req.use_cache,
                        previous_text=prev_text,
                        next_text=next_text,
                        native_speed=native_speed,
                        voice_settings=vs,
                    )
                    if cancel_event.is_set():
                        return None
                    sped_audio = decode_and_speedup(
                        mp3_bytes=mp3_bytes,
                        ffmpeg_path=ffmpeg_path,
                        speed=post_speed,
                    )
                    cleaned_audio = remove_silences_flawlessly(
                        audio=sped_audio,
                        silence_db=req.silence_db,
                        min_silence_ms=req.min_silence_ms,
                        crossfade_ms=req.crossfade_ms,
                    )

                    raw_dur = sped_audio.size / SAMPLE_RATE
                    clean_dur = cleaned_audio.size / SAMPLE_RATE
                    return {
                        "index": idx,
                        "line_number": line.line_number,
                        "speaker": line.speaker,
                        "voice_id": line.voice_id,
                        "text": line.text,
                        "from_cache": from_cache,
                        "raw_duration": round(raw_dur, 3),
                        "clean_duration": round(clean_dur, 3),
                        "silence_cut": round(max(0.0, raw_dur - clean_dur), 3),
                        "audio": cleaned_audio,
                    }

                results: list[dict[str, Any] | None] = [None] * len(lines)
                completed = 0

                pool = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_TTS)
                try:
                    future_map = {
                        pool.submit(process_one, item): item[0] for item in job_inputs
                    }
                    for fut in as_completed(future_map):
                        if cancel_event.is_set():
                            break
                        res = fut.result()  # Raises immediately on first line error
                        if res is None:
                            continue
                        results[res["index"]] = res
                        completed += 1
                        emit(
                            "line_done",
                            {
                                "completed": completed,
                                "total": len(lines),
                                "index": res["index"],
                                "speaker": res["speaker"],
                                "text": res["text"],
                                "from_cache": res["from_cache"],
                                "raw_duration": res["raw_duration"],
                                "clean_duration": res["clean_duration"],
                                "silence_cut": res["silence_cut"],
                            },
                        )
                except Exception:
                    cancel_event.set()
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
                else:
                    pool.shutdown(wait=not cancel_event.is_set(), cancel_futures=True)

                if cancel_event.is_set():
                    return

                emit(
                    "status",
                    {
                        "stage": "stitching",
                        "message": "Stitching voices seamlessly with zero pauses & exporting MP3 + WAV...",
                    },
                )

                ordered_results = [r for r in results if r is not None]
                raw_clips: list[np.ndarray] = [r["audio"] for r in ordered_results]
                clip_vids: list[str] = [r["voice_id"] for r in ordered_results]

                # Per-speaker loudness normalization (balanced voices, zero fragment pumping)
                balanced_clips = normalize_clips_by_speaker(raw_clips, clip_vids)
                for r, norm_clip in zip(ordered_results, balanced_clips):
                    r["audio"] = norm_clip

                final_audio = stitch_dialogue_clips(
                    balanced_clips,
                    clip_vids,
                    crossfade_ms=req.crossfade_ms,
                    line_gap_ms=req.line_gap_ms,
                    speaker_gap_ms=req.speaker_gap_ms,
                )

                job_id = uuid.uuid4().hex
                safe_name = sanitize_filename(req.filename)
                job_dir = JOBS_DIR / job_id
                job_dir.mkdir(parents=True, exist_ok=True)

                mp3_path = job_dir / f"{safe_name}_final.mp3"
                wav_path = job_dir / f"{safe_name}_final.wav"
                export_audio(final_audio, mp3_path, ffmpeg_path)
                export_audio(final_audio, wav_path, ffmpeg_path)

                # Export each processed line separately + package all into a ZIP
                clips_dir = job_dir / "clips"
                clips_dir.mkdir(parents=True, exist_ok=True)
                clip_files: list[dict[str, Any]] = []
                zip_path = job_dir / f"{safe_name}_separate_clips.zip"

                with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
                    for clip_idx, r in enumerate(ordered_results, start=1):
                        safe_spk = re.sub(r"[^A-Za-z0-9_-]+", "_", r["speaker"]).strip("_") or "voice"
                        clip_name = f"{clip_idx:02d}_{safe_spk}.mp3"
                        clip_path = clips_dir / clip_name
                        export_audio(r["audio"], clip_path, ffmpeg_path)
                        zf.write(clip_path, arcname=clip_name)
                        clip_files.append(
                            {
                                "clip_index": clip_idx,
                                "filename": clip_name,
                                "url": f"/api/download/{job_id}/clip/{clip_idx}",
                            }
                        )

                meta_path = job_dir / "meta.json"
                meta_path.write_text(
                    json.dumps(
                        {
                            "mp3": mp3_path.name,
                            "wav": wav_path.name,
                            "zip": zip_path.name,
                            "clips": {str(c["clip_index"]): c["filename"] for c in clip_files},
                        }
                    ),
                    encoding="utf-8",
                )

                total_raw = sum(r["raw_duration"] for r in ordered_results)
                final_dur = final_audio.size / SAMPLE_RATE
                total_cut = max(0.0, total_raw - final_dur)

                emit(
                    "complete",
                    {
                        "job_id": job_id,
                        "mp3_url": f"/api/download/{job_id}/mp3",
                        "wav_url": f"/api/download/{job_id}/wav",
                        "zip_url": f"/api/download/{job_id}/zip",
                        "filename_base": f"{safe_name}_final",
                        "zip_filename": zip_path.name,
                        "raw_duration": round(total_raw, 2),
                        "final_duration": round(final_dur, 2),
                        "silence_removed": round(total_cut, 2),
                        "speed": req.speed,
                        "line_count": len(ordered_results),
                        "lines": [
                            {
                                "index": r["index"],
                                "clip_index": clip_idx,
                                "clip_filename": clip_files[clip_idx - 1]["filename"],
                                "clip_url": clip_files[clip_idx - 1]["url"],
                                "speaker": r["speaker"],
                                "text": r["text"],
                                "raw_duration": r["raw_duration"],
                                "clean_duration": r["clean_duration"],
                                "silence_cut": r["silence_cut"],
                                "from_cache": r["from_cache"],
                            }
                            for clip_idx, r in enumerate(ordered_results, start=1)
                        ],
                    },
                )
            except Exception as exc:  # noqa: BLE001
                emit("error", {"message": str(exc)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        worker_task = asyncio.create_task(asyncio.to_thread(run_pipeline))
        deadline = time.monotonic() + 600.0  # 10-minute hard safety cap
        try:
            while time.monotonic() < deadline:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                ev_name, ev_data = item
                yield sse_event(ev_name, ev_data)
            else:
                cancel_event.set()
                yield sse_event("error", {"message": "Generation timed out."})
        finally:
            cancel_event.set()
            await worker_task

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/download/{job_id}/clip/{clip_index}")
async def download_individual_clip(
    job_id: str, clip_index: int, download: int = 0
) -> FileResponse:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID.")

    job_dir = JOBS_DIR / job_id
    meta_path = job_dir / "meta.json"
    if not meta_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Audio expired or not found. Please generate again.",
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    clips_map = meta.get("clips") or {}
    clip_name = clips_map.get(str(clip_index))
    if not clip_name:
        raise HTTPException(status_code=404, detail="Individual clip not found.")

    target_file = job_dir / "clips" / clip_name
    if not target_file.exists():
        raise HTTPException(status_code=404, detail="Clip file not found.")

    return FileResponse(
        path=str(target_file),
        media_type="audio/mpeg",
        filename=target_file.name if download == 1 else None,
    )


@app.get("/api/download/{job_id}/{fmt}")
async def download_audio(job_id: str, fmt: str, download: int = 0) -> FileResponse:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID.")
    if fmt not in {"mp3", "wav", "zip"}:
        raise HTTPException(status_code=400, detail="Format must be 'mp3', 'wav', or 'zip'.")

    job_dir = JOBS_DIR / job_id
    meta_path = job_dir / "meta.json"
    if not meta_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Audio expired or not found. Please generate again.",
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if fmt not in meta:
        raise HTTPException(status_code=404, detail="Requested output format not found.")

    target_file = job_dir / meta[fmt]
    if not target_file.exists():
        raise HTTPException(status_code=404, detail="Audio file not found.")

    media_types = {
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "zip": "application/zip",
    }
    force_download = download == 1 or fmt == "zip"
    return FileResponse(
        path=str(target_file),
        media_type=media_types[fmt],
        filename=target_file.name if force_download else None,
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("web_app:app", host="0.0.0.0", port=port, reload=False)
