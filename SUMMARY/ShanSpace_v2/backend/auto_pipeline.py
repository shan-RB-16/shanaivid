"""
Auto Studio: topic -> finished Short, in one job.

    1. script   (Ollama / Qwen3)    -> hook, twist, loop line, CTA, per-beat image prompts
    2. review   (optional pause)    -> you can edit the script before anything expensive runs
    3. voice    (Qwen3-TTS)         -> one clip per beat, so timings are EXACT
    4. images   (ComfyUI / SDXL)    -> one picture per beat
    5. audio    (procedural)        -> royalty-free music bed + sound effects
    6. render   (FFmpeg)            -> motion, captions, hook, CTA, ducked music, loudness

Models are used one at a time and released in between (8 GB VRAM friendly).
"""
import json
import re
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import numpy as np
import soundfile as sf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import audio_gen
import renderer
import shorts_script
import subtitles_ass
from config import (DURATIONS, FPS, FFMPEG_EXE, FFPROBE_EXE, GENERATED_AUDIO_DIR, IMAGE_DIR, MUSIC_DIR,
                    RESOLUTIONS, TEMP_DIR, VIDEO_DIR, VOICE_DIR)

SPEAKERS = ["Ryan", "Aiden"]


class Deps:
    """Hooks into the heavy models living in main.py (kept injectable so the pipeline is testable)."""

    def __init__(self, synth, gen_image, unload_tts=None, free_image_vram=None, generate_script=None, unload_llm=None):
        self.synth = synth                          # (text, speaker) -> (np.ndarray mono float32, sample_rate)
        self.gen_image = gen_image                  # (prompt, orientation) -> filename inside IMAGE_DIR
        self.unload_tts = unload_tts or (lambda: None)
        self.free_image_vram = free_image_vram or (lambda: None)
        self.generate_script = generate_script or shorts_script.generate_script
        self.unload_llm = unload_llm or shorts_script.unload_ollama_model


# ---------------------------------------------------------------------------- request models
class SubtitleOptions(BaseModel):
    position: str = "lower"
    font: str = "Anton"
    size: float = Field(1.0, ge=0.5, le=1.8)
    color: str = "#FFFFFF"
    highlight: str = "#FFD400"
    outline_color: str = "#000000"
    outline: float = Field(1.0, ge=0.0, le=2.5)
    uppercase: bool = True
    box: bool = False
    words_per_line: int = Field(3, ge=1, le=6)


class MusicOptions(BaseModel):
    mode: str = "builtin"                 # builtin | library | none
    mood: str = "mysterious"
    filename: str | None = None
    volume: float = Field(0.28, ge=0.0, le=1.0)


class AutoRequest(BaseModel):
    topic: str
    duration: int = 60
    resolution: str = "1080x1920"
    speaker: str = "Ryan"
    subtitles: SubtitleOptions = SubtitleOptions()
    music: MusicOptions = MusicOptions()
    sfx: bool = True
    progress_bar: bool = True
    hook_overlay: bool = True
    keyword_pops: bool = True
    cta_overlay: bool = True
    transition_style: str = "mixed"
    quality: str = "standard"
    channel_name: str = ""
    review_script: bool = True
    script: dict | None = None            # supply a finished script to skip generation


class ContinueRequest(BaseModel):
    script: dict | None = None            # your edited version


class PreviewRequest(BaseModel):
    subtitles: SubtitleOptions = SubtitleOptions()
    resolution: str = "1080x1920"


# ---------------------------------------------------------------------------- helpers
def _trim_silence(wav: np.ndarray, sr: int) -> np.ndarray:
    idx = np.where(np.abs(wav) > 0.012)[0]
    if not len(idx):
        return wav
    a = max(0, idx[0] - int(0.03 * sr))
    b = min(len(wav), idx[-1] + int(0.09 * sr))
    return wav[a:b]


def _validate(req: AutoRequest):
    if not req.topic.strip():
        raise HTTPException(400, "Type a topic first.")
    if req.duration not in DURATIONS:
        raise HTTPException(400, f"Choose one of {DURATIONS} seconds.")
    if req.resolution not in RESOLUTIONS:
        raise HTTPException(400, "Unsupported resolution.")
    if req.speaker not in SPEAKERS:
        raise HTTPException(400, "Unsupported speaker.")
    if req.quality not in renderer.QUALITY:
        raise HTTPException(400, "Unsupported quality.")
    if req.transition_style not in renderer.TRANSITION_STYLES:
        raise HTTPException(400, "Unsupported transition style.")
    if req.subtitles.position not in subtitles_ass.POSITIONS:
        raise HTTPException(400, "Unsupported subtitle position.")
    if req.music.mode not in ("builtin", "library", "none"):
        raise HTTPException(400, "Unsupported music mode.")
    if req.music.mode == "builtin" and req.music.mood not in audio_gen.MOODS:
        raise HTTPException(400, "Unsupported music mood.")
    if req.music.mode == "library":
        name = req.music.filename or ""
        if Path(name).name != name or not (MUSIC_DIR / name).is_file():
            raise HTTPException(400, "Choose a track from your music library.")


def _clean_script(script: dict) -> dict:
    beats = []
    for b in script.get("beats", []):
        text = shorts_script.clean_for_tts(str(b.get("narration", "")))
        if not text:
            continue
        beats.append({
            "role": b.get("role", "setup") if b.get("role") in shorts_script.ROLES else "setup",
            "narration": text,
            "visual": str(b.get("visual", "")).strip() or f"Cinematic space scene illustrating: {text}",
            "keyword": re.sub(r"[^A-Za-z0-9 ?!']", "", str(b.get("keyword", ""))).upper().strip()[:22],
        })
    if len(beats) < 3:
        raise ValueError("The script needs at least 3 beats.")
    beats[0]["role"] = "hook"
    out = {**script, "beats": beats}
    out["cta"] = shorts_script.clean_for_tts(str(script.get("cta", ""))) or "Follow for part two, and comment what you think."
    out["hook_text"] = str(script.get("hook_text", "")).upper().strip()[:40]
    return out


# ---------------------------------------------------------------------------- the pipeline
class AutoPipeline:
    def __init__(self, deps: Deps):
        self.deps = deps
        self.jobs: dict[str, dict] = {}
        self.cancels: dict[str, threading.Event] = {}
        self.lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=1)      # one heavy job at a time (GPU safety)

    # --- job state
    def set(self, job_id: str, **changes):
        with self.lock:
            self.jobs[job_id].update(changes)

    def public(self, job_id: str) -> dict:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "Job not found.")
            return {k: v for k, v in job.items() if not k.startswith("_")}

    def check_cancel(self, job_id: str):
        if self.cancels[job_id].is_set():
            raise renderer.Cancelled()

    def start(self, req: AutoRequest) -> str:
        job_id = uuid4().hex[:12]
        self.cancels[job_id] = threading.Event()
        with self.lock:
            self.jobs[job_id] = {
                "job_id": job_id, "status": "queued", "stage": "Queued", "progress": 0, "warnings": [],
                "script": None, "video_url": "", "error": "", "created": time.time(), "_req": req,
            }
        self.executor.submit(self.run_script_phase, job_id)
        return job_id

    def resume(self, job_id: str, script: dict | None):
        job = self.public(job_id)
        if job["status"] != "awaiting_review":
            raise HTTPException(400, "This job is not waiting for review.")
        try:
            clean = _clean_script(script) if script else job["script"]
        except ValueError as error:
            raise HTTPException(400, str(error))
        self.set(job_id, script=clean, status="queued", stage="Queued")
        self.executor.submit(self.run_render_phase, job_id)

    def cancel(self, job_id: str):
        self.public(job_id)
        self.cancels[job_id].set()
        self.set(job_id, stage="Cancelling...")

    # --- phase 1: script
    def run_script_phase(self, job_id: str):
        req: AutoRequest = self.jobs[job_id]["_req"]
        try:
            self.set(job_id, status="running", stage="Writing script with Qwen3", progress=3)
            if req.script:
                script = _clean_script(req.script)
            else:
                script = self.deps.generate_script(req.topic, req.duration)
                self.deps.unload_llm()
            self.set(job_id, script=script, progress=8)
            if req.review_script:
                self.set(job_id, status="awaiting_review", stage="Script ready - review it, then continue", progress=8)
                return
            self.run_render_phase(job_id)
        except renderer.Cancelled:
            self.set(job_id, status="cancelled", stage="Cancelled")
        except Exception as error:
            traceback.print_exc()
            self.set(job_id, status="failed", stage="Script generation failed", error=str(error))

    # --- phase 2: everything else
    def run_render_phase(self, job_id: str):
        req: AutoRequest = self.jobs[job_id]["_req"]
        script = self.jobs[job_id]["script"]
        res = RESOLUTIONS[req.resolution]
        W, H = res["w"], res["h"]
        job_dir = TEMP_DIR / f"job_{job_id}"
        job_dir.mkdir(parents=True, exist_ok=True)
        runner = renderer.FFmpegRunner(self.cancels[job_id])
        warnings: list[str] = []
        try:
            self.set(job_id, status="running")

            # ---------------- voice
            beats = [dict(b) for b in script["beats"]]
            beats.append({"role": "cta", "narration": script["cta"], "visual": "", "keyword": ""})
            sr = None
            parts, cursor = [], 0.0
            for i, beat in enumerate(beats):
                self.check_cancel(job_id)
                self.set(job_id, stage=f"Recording narration {i + 1}/{len(beats)}", progress=8 + int(22 * i / len(beats)))
                wav, sr_i = self.deps.synth(beat["narration"], req.speaker)
                wav = _trim_silence(np.asarray(wav, dtype=np.float32).reshape(-1), sr_i)
                sr = sr or sr_i
                if sr_i != sr:
                    raise RuntimeError("TTS returned different sample rates between beats.")
                pre = 0.45 if beat["role"] == "twist" else 0.28 if beat["role"] == "cta" else 0.0 if i == 0 else 0.10
                post = 0.14 if beat["role"] != "cta" else 0.8          # tail on the last beat = breathing room + loop point
                beat["start"] = cursor
                beat["speech_start"] = cursor + pre
                beat["speech_end"] = cursor + pre + len(wav) / sr
                beat["end"] = beat["speech_end"] + post
                beat["dur"] = beat["end"] - beat["start"]
                parts.append(np.zeros(int((pre) * sr), dtype=np.float32))
                parts.append(wav)
                parts.append(np.zeros(int(post * sr), dtype=np.float32))
                cursor = beat["end"]
            narration = np.concatenate(parts)
            peak = float(np.max(np.abs(narration))) or 1.0
            narration = narration / peak * 10 ** (-1 / 20)
            total = len(narration) / sr
            narration_name = f"auto_{job_id}.wav"
            sf.write(VOICE_DIR / narration_name, narration, sr)
            self.deps.unload_tts()
            self.set(job_id, progress=30, stage="Narration done", narration_seconds=round(total, 1))

            # ---------------- images
            reuse_prev = None
            images: list[Path | None] = []
            for i, beat in enumerate(beats):
                self.check_cancel(job_id)
                if beat["role"] == "cta":
                    images.append(images[-1])
                    continue
                self.set(job_id, stage=f"Painting scene {i + 1}/{len(beats) - 1}", progress=30 + int(40 * i / (len(beats) - 1)))
                path = None
                for attempt in range(2):
                    try:
                        name = self.deps.gen_image(shorts_script.full_prompt_for_image(beat["visual"]), res["orientation"])
                        path = IMAGE_DIR / name
                        break
                    except Exception as error:      # one retry, then reuse the previous picture rather than fail the video
                        last = str(error)
                if path is None:
                    if reuse_prev is None:
                        raise RuntimeError(f"Image generation failed for the first scene: {last}")
                    warnings.append(f"Scene {i + 1}: image failed ({last[:120]}), previous image reused.")
                    path = reuse_prev
                reuse_prev = path
                images.append(path)
            self.deps.free_image_vram()
            self.set(job_id, progress=70, warnings=warnings)

            # ---------------- audio beds
            self.check_cancel(job_id)
            self.set(job_id, stage="Composing music and sound effects", progress=71)
            music = None
            if req.music.mode == "builtin":
                music = {"path": audio_gen.make_music_file(total + 1.0, req.music.mood, f"music_{job_id}"), "loop": False}
            elif req.music.mode == "library":
                music = {"path": MUSIC_DIR / req.music.filename, "loop": True}

            twist_i = next((i for i, b in enumerate(beats) if b["role"] == "twist"), None)
            events = [{"t": 0.0, "type": "impact", "gain": 0.45}]
            if twist_i is not None:
                ts = beats[twist_i]["speech_start"]
                events += [{"t": ts, "type": "riser", "gain": 0.55}, {"t": ts, "type": "impact", "gain": 0.95}]
            for i in range(1, len(beats)):
                if beats[i]["role"] != beats[i - 1]["role"] and beats[i]["role"] not in ("twist", "cta") and req.transition_style != "cuts":
                    events.append({"t": beats[i]["start"] - 0.1, "type": "whoosh", "gain": 0.45})
                if req.keyword_pops and beats[i].get("keyword") and beats[i]["role"] != "hook":
                    events.append({"t": beats[i]["speech_start"] + 0.12, "type": "pop", "gain": 0.6})
            if req.cta_overlay:
                events += [{"t": total * 0.46, "type": "ding", "gain": 0.7}, {"t": max(0.0, total - 2.5), "type": "ding", "gain": 0.7}]
            sfx = audio_gen.build_sfx_track(events, total, f"sfx_{job_id}") if req.sfx else None

            # ---------------- scenes
            first_seen = set()
            scenes = []
            motion_cycle = renderer.MOTIONS
            for i, beat in enumerate(beats):
                role = beat["role"]
                motion = ("punch" if role in ("twist",) else "zoom_in" if role == "hook" else "zoom_out" if role == "cta"
                          else motion_cycle[i % len(motion_cycle)])
                scenes.append({"kind": "image", "path": images[i], "start": beat["start"], "dur": beat["dur"], "role": role,
                               "motion": motion, "first_of_role": role not in first_seen})
                first_seen.add(role)
            renderer.plan_transitions(scenes, req.transition_style)

            # ---------------- captions / overlays file
            style = req.subtitles.model_dump()
            font_info = renderer.resolve_font(style["font"])
            family = renderer._stage_fonts(job_dir, style["font"])
            style["font"] = family
            ass = subtitles_ass.build_ass(
                beats, W, H, total, style, hook_text=script.get("hook_text", ""), channel_name=req.channel_name,
                effects={"hook": req.hook_overlay, "keywords": req.keyword_pops, "cta": req.cta_overlay},
                font_file=font_info["file"])
            (job_dir / "overlay.ass").write_text(ass, encoding="utf-8")

            # ---------------- clips
            clip_files = []
            for i, sc in enumerate(scenes):
                self.check_cancel(job_id)
                self.set(job_id, stage=f"Animating scene {i + 1}/{len(scenes)}", progress=74 + int(16 * i / len(scenes)))
                clip = job_dir / f"c{i:03d}.mp4"
                renderer.render_clip(sc, clip, W, H, FPS, req.quality, runner)
                clip_files.append(clip)

            # ---------------- final composite
            slug = re.sub(r"[^a-z0-9]+", "-", req.topic.lower()).strip("-")[:40] or "space"
            out_name = f"shorts_{slug}_{job_id[:6]}.mp4"
            out_path = VIDEO_DIR / out_name

            def on_progress(frac: float):
                self.set(job_id, progress=90 + int(9 * frac), stage="Final render: effects, captions, audio mix")

            renderer.compose(job_dir, scenes, clip_files, VOICE_DIR / narration_name, music, sfx, "overlay.ass", out_path,
                             W, H, FPS, total, req.quality, req.progress_bar, req.music.volume, runner, on_progress)
            if not out_path.is_file() or out_path.stat().st_size == 0:
                raise RuntimeError("FFmpeg finished but no video was created.")

            # ---------------- extras: SRT + metadata for upload
            (VIDEO_DIR / f"{out_path.stem}.srt").write_text(subtitles_ass.build_srt(beats, req.subtitles.uppercase), encoding="utf-8")
            meta = {
                "title": script.get("title", ""), "description": script.get("description", ""),
                "hashtags": script.get("hashtags", []), "claims_to_verify": script.get("claims_to_verify", []),
                "script": [b["narration"] for b in beats], "settings": req.model_dump(exclude={"script"}),
                "duration_seconds": round(total, 2), "video": out_name,
            }
            (VIDEO_DIR / f"{out_path.stem}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

            import shutil
            shutil.rmtree(job_dir, ignore_errors=True)
            self.set(job_id, status="completed", stage="Your Short is ready", progress=100, filename=out_name,
                     video_url=f"/api/video/{out_name}", srt_url=f"/api/auto/download/{out_path.stem}.srt",
                     meta_url=f"/api/auto/download/{out_path.stem}.json", meta=meta, warnings=warnings)
        except renderer.Cancelled:
            runner.kill()
            self.set(job_id, status="cancelled", stage="Cancelled")
        except Exception as error:
            traceback.print_exc()
            runner.kill()
            self.set(job_id, status="failed", stage="Failed", error=f"{error}\n(Temp files kept in {job_dir} for debugging)")


# ---------------------------------------------------------------------------- API
def create_router(deps: Deps) -> APIRouter:
    router = APIRouter(prefix="/api/auto", tags=["auto-studio"])
    pipeline = AutoPipeline(deps)

    @router.get("/options")
    def options():
        fonts = renderer.list_fonts()
        return {
            "durations": DURATIONS,
            "resolutions": [{"id": k, "label": v["label"]} for k, v in RESOLUTIONS.items()],
            "positions": [{"id": k, "label": v["label"], "y": v["y"]} for k, v in subtitles_ass.POSITIONS.items()],
            "fonts": [{"family": f["family"], "source": f["source"]} for f in fonts],
            "moods": [{"id": k, "label": v["label"]} for k, v in audio_gen.MOODS.items()],
            "library": audio_gen.list_music_library(),
            "transitions": [{"id": k, "label": v} for k, v in renderer.TRANSITION_STYLES.items()],
            "qualities": [{"id": k, "label": v["label"]} for k, v in renderer.QUALITY.items()],
            "speakers": SPEAKERS,
            "defaults": {"subtitles": subtitles_ass.DEFAULT_STYLE},
            "encoder": renderer.encoder() if FFMPEG_EXE.is_file() else "ffmpeg-missing",
        }

    @router.post("/start")
    def start(req: AutoRequest):
        _validate(req)
        if not FFMPEG_EXE.is_file() or not FFPROBE_EXE.is_file():
            raise HTTPException(500, "FFmpeg/FFprobe not found. Check /api/video-tools/health and config.py.")
        return {"success": True, "job_id": pipeline.start(req)}

    @router.get("/job/{job_id}")
    def job(job_id: str):
        return pipeline.public(job_id)

    @router.post("/job/{job_id}/continue")
    def cont(job_id: str, body: ContinueRequest):
        pipeline.resume(job_id, body.script)
        return {"success": True}

    @router.post("/job/{job_id}/cancel")
    def cancel(job_id: str):
        pipeline.cancel(job_id)
        return {"success": True}

    @router.post("/preview-subtitles")
    def preview(req: PreviewRequest):
        if req.resolution not in RESOLUTIONS or req.subtitles.position not in subtitles_ass.POSITIONS:
            raise HTTPException(400, "Bad preview options.")
        images = sorted(IMAGE_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
        try:
            png = renderer.render_style_preview(req.subtitles.model_dump(), req.resolution, images[0] if images else None,
                                                TEMP_DIR / "preview")
        except Exception as error:
            raise HTTPException(500, f"Preview failed: {error}")
        return Response(content=png, media_type="image/png")

    @router.get("/download/{filename}")
    def download(filename: str):
        if Path(filename).name != filename or Path(filename).suffix.lower() not in (".srt", ".json"):
            raise HTTPException(400, "Invalid file.")
        path = VIDEO_DIR / filename
        if not path.is_file():
            raise HTTPException(404, "File not found.")
        return FileResponse(path, filename=filename)

    return router
