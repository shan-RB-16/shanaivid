# ---------------------------------------------------------------------------
# ShanSpace API  (v2)
# config MUST be imported first: it redirects every cache / temp folder to X:
# ---------------------------------------------------------------------------
import config  # noqa: E402  (keep this as the first import)

import gc
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import sleep, time
from uuid import uuid4

import numpy as np
import requests
import soundfile as sf
import torch

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from qwen_tts import Qwen3TTSModel

from config import (FFMPEG_EXE, FFPROBE_EXE, FOOTAGE_DIR, IMAGE_DIR, MUSIC_DIR, SFX_DIR, TEMP_DIR,
                    VIDEO_DIR, VOICE_DIR, COMFYUI_URL, IMAGE_CHECKPOINT, OLLAMA_MODEL, OLLAMA_URL,
                    TTS_MODEL_NAME)

app = FastAPI(title="ShanSpace API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------------------
# OLLAMA CONFIGURATION
# --------------------------------

MODEL = OLLAMA_MODEL


class ScriptRequest(BaseModel):
    topic: str
    duration: int = 60


@app.get("/")
def home():
    return {"message": "ShanSpace API is running", "model": MODEL}


@app.get("/health")
def health():
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=5)
        response.raise_for_status()
        models = [model["name"] for model in response.json().get("models", [])]
        return {"status": "online", "ollama": True, "models": models}
    except requests.RequestException:
        return {"status": "offline", "ollama": False}



@app.get("/api/video-tools/health")
def video_tools_health():
    tools = {}

    for name, executable in [
        ("ffmpeg", FFMPEG_EXE),
        ("ffprobe", FFPROBE_EXE),
    ]:
        if not executable.is_file():
            tools[name] = {
                "available": False,
                "error": "Executable not found",
            }
            continue

        try:
            result = subprocess.run(
                [str(executable), "-version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )

            tools[name] = {
                "available": True,
                "version": result.stdout.splitlines()[0],
            }
        except Exception as error:
            tools[name] = {
                "available": False,
                "error": str(error),
            }

    return {
        "success": all(tool["available"] for tool in tools.values()),
        "tools": tools,
    }

@app.post("/api/generate-script")
def generate_script(request: ScriptRequest):
    if not request.topic.strip():
        raise HTTPException(status_code=400, detail="Topic cannot be empty")
    if request.duration not in [45, 60, 90, 120]:
        raise HTTPException(status_code=400, detail="Choose 45, 60, 90 or 120 seconds")

    prompt = f"""
You are a professional space documentary scriptwriter.

Create a YouTube Shorts script about: {request.topic}
Target duration: {request.duration} seconds.

Requirements:
- Write engaging cinematic narration.
- Start with a powerful hook.
- Keep the science accurate.
- Use simple, natural spoken English.
- Include a strong ending.
- Do not invent scientific facts.
- Return only the narration script.
- Do not include explanations or thinking.
- Phrase uncertain claims cautiously.

 /no_think
"""
    try:
        response = requests.post(
            OLLAMA_URL,
            json={"model": MODEL, "prompt": prompt, "stream": False, "keep_alive": "30s"},
            timeout=300,
        )
        response.raise_for_status()
        result = response.json()
        return {
            "success": True,
            "topic": request.topic,
            "duration": request.duration,
            "script": result.get("response", "").strip(),
        }
    except requests.RequestException as error:
        raise HTTPException(status_code=503, detail=f"Ollama generation failed: {error}")


# --------------------------------
# QWEN3-TTS CONFIGURATION
# --------------------------------


tts_model = None
tts_lock = Lock()
jobs_lock = Lock()
voice_jobs = {}
voice_executor = ThreadPoolExecutor(max_workers=1)


def unload_tts_model():
    """Free the TTS model and its VRAM so SDXL (ComfyUI) has room on the 8 GB GPU."""
    global tts_model
    with tts_lock:
        tts_model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()


def get_tts_model():
    global tts_model
    if tts_model is None:
        print("Loading Qwen3-TTS on RTX 4060...")
        tts_model = Qwen3TTSModel.from_pretrained(
            TTS_MODEL_NAME,
            device_map="cuda:0",
            dtype=torch.bfloat16,
        )
        print("Qwen3-TTS loaded successfully!")
    return tts_model


class VoiceRequest(BaseModel):
    text: str
    speaker: str = "Ryan"


def split_text_into_chunks(text: str, max_chars: int = 260):
    """Split at sentence boundaries where possible; preserve all narration text."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        # Break exceptionally long sentences at word boundaries.
        pieces = []
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars + 1)
            if cut <= 0:
                cut = max_chars
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)

        for piece in pieces:
            candidate = f"{current} {piece}".strip()
            if current and len(candidate) > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = candidate

    if current:
        chunks.append(current)

    return chunks or [text.strip()]


def update_voice_job(job_id: str, **changes):
    with jobs_lock:
        if job_id in voice_jobs:
            voice_jobs[job_id].update(changes)


def run_voice_generation(job_id: str, text: str, speaker: str):
    try:
        chunks = split_text_into_chunks(text)
        total_chunks = len(chunks)
        audio_parts = []
        sample_rate = None

        update_voice_job(
            job_id,
            status="running",
            stage="Loading voice model",
            progress=2,
            completed_chunks=0,
            total_chunks=total_chunks,
        )

        # Keep model loading and all chunks under one lock to protect GPU memory.
        with tts_lock:
            model = get_tts_model()
            update_voice_job(job_id, stage="Generating narration", progress=5)

            for index, chunk in enumerate(chunks):
                wavs, chunk_sample_rate = model.generate_custom_voice(
                    text=chunk,
                    language="English",
                    speaker=speaker,
                )
                audio = np.asarray(wavs[0], dtype=np.float32).reshape(-1)

                if sample_rate is None:
                    sample_rate = chunk_sample_rate
                elif sample_rate != chunk_sample_rate:
                    raise RuntimeError("TTS chunks returned different sample rates.")

                audio_parts.append(audio)

                completed = index + 1
                progress = 5 + int((completed / total_chunks) * 85)
                update_voice_job(
                    job_id,
                    stage=f"Generating narration ({completed}/{total_chunks} chunks)",
                    progress=progress,
                    completed_chunks=completed,
                    total_chunks=total_chunks,
                )

        update_voice_job(job_id, stage="Combining and saving audio", progress=93)

        # Add a short natural pause between separately generated chunks.
        silence = np.zeros(int(sample_rate * 0.16), dtype=np.float32)
        combined_parts = []
        for index, part in enumerate(audio_parts):
            if index:
                combined_parts.append(silence)
            combined_parts.append(part)

        audio = np.concatenate(combined_parts) if combined_parts else np.zeros(1, dtype=np.float32)

        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0:
            target_peak = 10 ** (-1 / 20)
            audio = audio * (target_peak / peak)
        audio = np.clip(audio, -1.0, 1.0)

        filename = f"shan_voice_{uuid4().hex[:10]}.wav"
        output_path = VOICE_DIR / filename
        sf.write(output_path, audio, sample_rate)

        update_voice_job(
            job_id,
            status="completed",
            stage="Completed",
            progress=100,
            filename=filename,
            audio_url=f"/api/voice/{filename}",
            sample_rate=sample_rate,
            speaker=speaker,
        )

    except Exception as error:
        print("TTS generation error:", error)
        update_voice_job(
            job_id,
            status="failed",
            stage="Generation failed",
            error=str(error),
        )
    finally:
        unload_tts_model()


@app.post("/api/generate-voice")
def generate_voice(request: VoiceRequest):
    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Narration text cannot be empty.")
    if len(request.text) > 10000:
        raise HTTPException(status_code=400, detail="Narration is too long. Maximum 10000 characters.")
    if request.speaker not in ["Ryan", "Aiden"]:
        raise HTTPException(status_code=400, detail="Unsupported speaker.")

    job_id = uuid4().hex
    with jobs_lock:
        voice_jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "stage": "Queued",
            "progress": 0,
            "completed_chunks": 0,
            "total_chunks": 0,
        }

    voice_executor.submit(run_voice_generation, job_id, request.text.strip(), request.speaker)
    return {"success": True, "job_id": job_id, "status": "queued"}


@app.get("/api/voice-progress/{job_id}")
def get_voice_progress(job_id: str):
    with jobs_lock:
        job = voice_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Voice generation job not found.")
        return dict(job)


@app.get("/api/voice/{filename}")
def get_voice(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    file_path = VOICE_DIR / filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Audio not found")
    return FileResponse(file_path, media_type="audio/wav", filename=filename)


# --------------------------------
# COMFYUI / IMAGE STUDIO
# --------------------------------


image_jobs = {}
image_jobs_lock = Lock()
image_executor = ThreadPoolExecutor(max_workers=1)


class ImageRequest(BaseModel):
    prompt: str
    orientation: str = "portrait"


def update_image_job(job_id: str, **changes):
    with image_jobs_lock:
        if job_id in image_jobs:
            image_jobs[job_id].update(changes)


def comfy_free_memory():
    """Ask ComfyUI to unload SDXL from VRAM (it keeps it loaded otherwise)."""
    try:
        requests.post(f"{COMFYUI_URL}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
    except requests.RequestException:
        pass


def build_sdxl_workflow(prompt_text: str, orientation: str):
    dimensions = {
        "portrait": (832, 1216),
        "landscape": (1216, 832),
        "square": (1024, 1024),
    }
    width, height = dimensions[orientation]
    seed = int.from_bytes(os.urandom(4), "big")
    return {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": IMAGE_CHECKPOINT}},
        "2": {"class_type": "CLIPTextEncode",
              "inputs": {"text": prompt_text, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {
                  "text": "low quality, blurry, pixelated, distorted, deformed, bad anatomy, extra limbs, duplicate objects, text, watermark, logo, cartoon, illustration",
                  "clip": ["1", 1],
              }},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": width, "height": height, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {
                  "seed": seed, "steps": 25, "cfg": 7,
                  "sampler_name": "dpmpp_2m", "scheduler": "karras",
                  "denoise": 1,
                  "model": ["1", 0], "positive": ["2", 0],
                  "negative": ["3", 0], "latent_image": ["4", 0],
              }},
        "6": {"class_type": "VAEDecode",
              "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": "ShanSpace", "images": ["6", 0]}},
    }


def run_image_generation(job_id: str, prompt_text: str, orientation: str):
    try:
        update_image_job(job_id, status="running",
                         stage="Connecting to ComfyUI", progress=10)
        try:
            response = requests.get(f"{COMFYUI_URL}/system_stats", timeout=10)
            response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError(
                "Cannot connect to ComfyUI. Start it at http://127.0.0.1:8188."
            ) from error

        workflow = build_sdxl_workflow(prompt_text, orientation)
        response = requests.post(
            f"{COMFYUI_URL}/prompt",
            json={"prompt": workflow, "client_id": f"shanspace-{job_id}"},
            timeout=30,
        )
        if not response.ok:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text
            raise RuntimeError(f"ComfyUI rejected the workflow: {detail}")

        prompt_id = response.json().get("prompt_id")
        if not prompt_id:
            raise RuntimeError("ComfyUI did not return a prompt ID.")

        update_image_job(job_id, stage="Generating image with SDXL", progress=25)
        deadline = time() + 600
        history_item = None

        while time() < deadline:
            response = requests.get(
                f"{COMFYUI_URL}/history/{prompt_id}", timeout=15
            )
            response.raise_for_status()
            history_item = response.json().get(prompt_id)
            if history_item and history_item.get("outputs"):
                break
            update_image_job(
                job_id,
                stage="Generating image with SDXL (GPU working)",
                progress=35,
            )
            sleep(2)
        else:
            raise TimeoutError("Image generation timed out after 10 minutes.")

        generated_image = None
        for node_output in history_item.get("outputs", {}).values():
            images = node_output.get("images", [])
            if images:
                generated_image = images[0]
                break
        if not generated_image:
            raise RuntimeError("ComfyUI finished but returned no image output.")

        update_image_job(job_id, stage="Saving image to ShanSpace", progress=90)
        response = requests.get(
            f"{COMFYUI_URL}/view",
            params={
                "filename": generated_image["filename"],
                "subfolder": generated_image.get("subfolder", ""),
                "type": generated_image.get("type", "output"),
            },
            timeout=60,
        )
        response.raise_for_status()

        filename = f"shan_image_{uuid4().hex[:10]}.png"
        (IMAGE_DIR / filename).write_bytes(response.content)
        update_image_job(
            job_id, status="completed", stage="Image generated and saved",
            progress=100, filename=filename, image_url=f"/api/image/{filename}",
        )
    except Exception as error:
        print("Image generation error:", error)
        update_image_job(
            job_id, status="failed", stage="Image generation failed",
            error=str(error),
        )


@app.post("/api/generate-image")
def generate_image(request: ImageRequest):
    if not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Image prompt cannot be empty.")
    if len(request.prompt) > 3000:
        raise HTTPException(status_code=400, detail="Image prompt is too long (maximum 3000 characters).")
    if request.orientation not in ["portrait", "landscape", "square"]:
        raise HTTPException(status_code=400, detail="Choose portrait, landscape or square.")

    job_id = uuid4().hex
    with image_jobs_lock:
        image_jobs[job_id] = {
            "job_id": job_id, "status": "queued",
            "stage": "Queued", "progress": 0,
        }
    image_executor.submit(
        run_image_generation, job_id, request.prompt.strip(), request.orientation
    )
    return {"success": True, "job_id": job_id, "status": "queued"}


@app.get("/api/image-progress/{job_id}")
def get_image_progress(job_id: str):
    with image_jobs_lock:
        job = image_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Image generation job not found.")
        return dict(job)


@app.get("/api/image/{filename}")
def get_image(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    file_path = IMAGE_DIR / filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(file_path, media_type="image/png", filename=filename)


# --------------------------------
# AUTOMATIC STORYBOARD IMAGE BATCHES
# --------------------------------

storyboard_jobs = {}
storyboard_jobs_lock = Lock()
storyboard_executor = ThreadPoolExecutor(max_workers=1)


class StoryboardImageRequest(BaseModel):
    script_text: str
    interval_seconds: int = 4
    duration_seconds: int = 60
    voice_filename: str | None = None
    orientation: str = "portrait"


def update_storyboard_job(job_id: str, **changes):
    with storyboard_jobs_lock:
        if job_id in storyboard_jobs:
            storyboard_jobs[job_id].update(changes)


# def create_storyboard_prompts(script_text: str, scene_count: int):
#     prompt = f"""Create a visual storyboard for a YouTube documentary video.
# Return ONLY valid JSON in this exact shape: {{"scenes":[{{"visual":"detailed image prompt"}}]}}.
# Create exactly {scene_count} different scenes in chronological order.
# Each visual must be a standalone SDXL image prompt with subject, action, environment, camera framing, lighting and cinematic documentary photography style.
# Keep the main subject and visual style consistent across scenes. Make each scene visibly different and relevant to the narration at that point. No text, subtitles, logos or watermarks in images.
# Narration script:
# {script_text}"""
#     response = requests.post(
#         OLLAMA_URL,
#         json={"model": MODEL, "prompt": prompt, "stream": False, "format": "json"},
#         timeout=180,
#     )
#     response.raise_for_status()
#     raw = response.json().get("response", "")
#     try:
#         data = __import__("json").loads(raw)
#         scenes = data.get("scenes", []) if isinstance(data, dict) else []
#     except (ValueError, TypeError):
#         scenes = []
#     visuals = [str(item.get("visual", "")).strip() for item in scenes if isinstance(item, dict)]
#     visuals = [item for item in visuals if item]
#     if len(visuals) < scene_count:
#         # Keep generation reliable if the local model returns fewer scenes than requested.
#         sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", script_text) if part.strip()]
#         while len(visuals) < scene_count:
#             segment = sentences[len(visuals) % len(sentences)] if sentences else script_text
#             visuals.append(
#                 f"Cinematic documentary photograph illustrating: {segment}. "
#                 "Photorealistic, dramatic natural lighting, detailed environment, vertical composition, no text or watermark."
#             )
#     return visuals[:scene_count]




def split_script_into_segments(script_text: str, scene_count: int):
    """
    Divide the narration into chronological sections.
    Each section corresponds to one visual interval.
    Word distribution approximates narration timing.
    """
    words = re.findall(r"\S+", script_text.strip())

    if not words:
        raise ValueError("The narration script is empty.")

    segments = []

    for index in range(scene_count):
        start = round(index * len(words) / scene_count)
        end = round((index + 1) * len(words) / scene_count)

        segment = " ".join(words[start:end]).strip()
        segments.append(segment)

    return segments


def create_storyboard_prompts(
    script_text: str,
    scene_count: int,
    duration: float,
    interval: int
):
    """
    Create exactly one visual prompt for every video interval.
    Each prompt is based on the narration assigned to that interval.
    """

    narration_segments = split_script_into_segments(
        script_text,
        scene_count
    )

    storyboard_input = []

    for index, narration in enumerate(narration_segments):
        start_time = index * interval
        end_time = min((index + 1) * interval, duration)

        storyboard_input.append({
            "scene_number": index + 1,
            "start_seconds": round(start_time, 2),
            "end_seconds": round(end_time, 2),
            "narration": narration
        })

    prompt = f"""
You are an expert cinematic documentary storyboard director.

Create a complete visual storyboard for the narration below.

VIDEO DURATION: {duration} seconds
IMAGE INTERVAL: Every {interval} seconds
REQUIRED SCENES: Exactly {scene_count}

SCENE INSTRUCTIONS:

1. Return exactly {scene_count} scenes.
2. Every scene must match its corresponding narration section.
3. Follow the narration in chronological order.
4. Do not skip any important event, idea, or visual detail.
5. Create a different visual for every scene.
6. If a narration section is short or empty, create a relevant
   continuation or visual development of the overall story.
7. Do not repeat the same image composition.
8. Maintain consistent visual style and subject appearance.
9. Use cinematic, photorealistic documentary imagery.
10. Include camera angle, environment, lighting, atmosphere,
    subject, and action in every image prompt.
11. Never generate text, subtitles, logos, labels, or watermarks.

IMPORTANT:
The narration section is the main reference for its image.
Do not create generic images unrelated to that section.

Return ONLY valid JSON in this format:

{{
  "scenes": [
    {{
      "scene_number": 1,
      "visual": "Detailed standalone image generation prompt"
    }}
  ]
}}

STORYBOARD SECTIONS:

{json.dumps(storyboard_input, ensure_ascii=False, indent=2)}

FULL ORIGINAL NARRATION:

{script_text}
"""

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "keep_alive": "30s"
        },
        timeout=300
    )

    response.raise_for_status()

    raw = response.json().get("response", "")

    try:
        data = json.loads(raw)
        generated_scenes = data.get("scenes", [])
    except (ValueError, TypeError):
        generated_scenes = []

    final_scenes = []

    for index, section in enumerate(storyboard_input):
        visual = ""

        if index < len(generated_scenes):
            item = generated_scenes[index]

            if isinstance(item, dict):
                visual = str(item.get("visual", "")).strip()

        # Never reuse another scene's prompt.
        # Generate a unique fallback from this section's narration.
        if not visual:
            narration = section["narration"] or script_text

            visual = (
                f"Cinematic photorealistic documentary scene illustrating: "
                f"{narration}. "
                f"Show a specific relevant subject, action and environment. "
                f"Use dramatic natural lighting, detailed composition, "
                f"realistic textures, cinematic camera framing. "
                f"No text, subtitles, logos or watermarks."
            )

        final_scenes.append({
            **section,
            "visual": visual
        })

    return final_scenes




def run_storyboard_image_batch(job_id: str, payload: dict):
    try:
        script_text = payload["script_text"].strip()
        duration = float(payload["duration_seconds"])

        if payload.get("voice_filename"):
            voice_path = safe_media_path(
                VOICE_DIR,
                payload["voice_filename"],
                {".wav"}
            )
            duration = get_audio_duration(voice_path)

        interval = int(payload["interval_seconds"])
        scene_count = max(1, min(200, int(np.ceil(duration / interval))))

        update_storyboard_job(
            job_id,
            status="running",
            stage=f"Planning {scene_count} storyboard scenes",
            progress=2,
            total_images=scene_count,
            video_duration=round(duration, 2),
        )

        # Generate a visual prompt for each timed narration segment
        visuals = create_storyboard_prompts(
            script_text,
            scene_count,
            duration,
            interval
        )

        generated_scenes = []

        # Generate one image for each storyboard scene
        for index, scene in enumerate(visuals, start=1):

            visual_prompt = scene["visual"]

            update_storyboard_job(
                job_id,
                stage=f"Generating image {index} of {scene_count}",
                progress=5 + int(((index - 1) / scene_count) * 90),
                current_image=index,
            )

            child_id = uuid4().hex

            with image_jobs_lock:
                image_jobs[child_id] = {
                    "job_id": child_id,
                    "status": "queued",
                    "stage": "Queued",
                    "progress": 0,
                }

            # Use the existing image queue
            image_executor.submit(
                run_image_generation,
                child_id,
                visual_prompt,
                payload["orientation"]
            ).result()

            with image_jobs_lock:
                child_job = dict(image_jobs.get(child_id, {}))

            if child_job.get("status") != "completed":
                raise RuntimeError(
                    f"Image {index}/{scene_count} failed: "
                    f"{child_job.get('error', 'Unknown image error')}"
                )

            generated_scenes.append({
                "kind": "image",
                "filename": child_job["filename"],
                "prompt": visual_prompt,
                "narration": scene["narration"],
                "scene_number": index,
                "start_seconds": scene["start_seconds"],
                "end_seconds": scene["end_seconds"],
            })

            update_storyboard_job(
                job_id,
                progress=5 + int((index / scene_count) * 90),
                generated_images=len(generated_scenes),
                scenes=generated_scenes,
            )

        # Mark the storyboard job as completed
        update_storyboard_job(
            job_id,
            status="completed",
            stage="All storyboard images generated",
            progress=100,
            scenes=generated_scenes,
            generated_images=len(generated_scenes),
        )

    except Exception as error:
        print("Storyboard image batch error:", error)

        update_storyboard_job(
            job_id,
            status="failed",
            stage="Storyboard generation failed",
            error=str(error)
        )


@app.post("/api/generate-storyboard-images")
def generate_storyboard_images(request: StoryboardImageRequest):
    if not request.script_text.strip():
        raise HTTPException(status_code=400, detail="Add a script before generating storyboard images.")
    if request.interval_seconds not in (3, 4, 5):
        raise HTTPException(status_code=400, detail="Choose a 3, 4 or 5 second image interval.")
    if request.duration_seconds < 3 or request.duration_seconds > 600:
        raise HTTPException(status_code=400, detail="Video duration must be between 3 and 600 seconds.")
    if request.orientation not in ("portrait", "landscape", "square"):
        raise HTTPException(status_code=400, detail="Choose portrait, landscape or square orientation.")
    if request.voice_filename:
        try:
            safe_media_path(VOICE_DIR, request.voice_filename, {".wav"})
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))

    job_id = uuid4().hex
    payload = request.model_dump() if hasattr(request, "model_dump") else request.dict()
    with storyboard_jobs_lock:
        storyboard_jobs[job_id] = {
            "job_id": job_id, "status": "queued", "stage": "Queued", "progress": 0,
            "generated_images": 0, "total_images": 0, "scenes": [],
        }
    storyboard_executor.submit(run_storyboard_image_batch, job_id, payload)
    return {"success": True, "job_id": job_id, "status": "queued"}


@app.get("/api/storyboard-images-progress/{job_id}")
def get_storyboard_images_progress(job_id: str):
    with storyboard_jobs_lock:
        job = storyboard_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Storyboard image job not found.")
        return dict(job)


# --------------------------------
# VIDEO STUDIO - MEDIA LIBRARY + CINEMATIC RENDERER
# --------------------------------


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".ogg"}
TRANSITIONS = {"fade", "dissolve", "smoothleft", "wipeleft", "circleopen", "pixelize", "radial"}


def list_media(folder: Path, extensions: set[str], route: str):
    result = []
    for file in sorted(folder.iterdir()):
        if file.is_file() and file.suffix.lower() in extensions:
            result.append({"filename": file.name, "url": f"{route}/{file.name}", "size": file.stat().st_size})
    return result


@app.get("/api/video-assets")
def get_video_assets():
    images = [
        {"filename": file.name, "url": f"/api/image/{file.name}", "size": file.stat().st_size}
        for file in sorted(IMAGE_DIR.glob("*.png")) if file.is_file()
    ]
    voices = [
        {"filename": file.name, "url": f"/api/voice/{file.name}", "size": file.stat().st_size}
        for file in sorted(VOICE_DIR.glob("*.wav")) if file.is_file()
    ]
    return {
        "success": True,
        "images": images,
        "voices": voices,
        "clips": list_media(FOOTAGE_DIR, VIDEO_EXTENSIONS, "/api/footage"),
        "music": list_media(MUSIC_DIR, AUDIO_EXTENSIONS, "/api/music"),
        "sfx": list_media(SFX_DIR, AUDIO_EXTENSIONS, "/api/sfx"),
    }


def safe_media_path(folder: Path, filename: str, extensions: set[str]) -> Path:
    if Path(filename).name != filename:
        raise ValueError(f"Invalid media filename: {filename}")
    path = folder / filename
    if path.suffix.lower() not in extensions or not path.is_file():
        raise ValueError(f"Media file not found or unsupported: {filename}")
    return path


@app.get("/api/footage/{filename}")
def get_footage(filename: str):
    try:
        path = safe_media_path(FOOTAGE_DIR, filename, VIDEO_EXTENSIONS)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    return FileResponse(path, media_type="video/mp4" if path.suffix.lower() == ".mp4" else "application/octet-stream")


@app.get("/api/music/{filename}")
def get_music(filename: str):
    try:
        path = safe_media_path(MUSIC_DIR, filename, AUDIO_EXTENSIONS)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    return FileResponse(path, media_type="audio/mpeg" if path.suffix.lower() == ".mp3" else "application/octet-stream")


@app.get("/api/sfx/{filename}")
def get_sfx(filename: str):
    try:
        path = safe_media_path(SFX_DIR, filename, AUDIO_EXTENSIONS)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    return FileResponse(path, media_type="audio/mpeg" if path.suffix.lower() == ".mp3" else "application/octet-stream")


video_jobs = {}
video_jobs_lock = Lock()
video_executor = ThreadPoolExecutor(max_workers=1)


class VideoScene(BaseModel):
    kind: str
    filename: str
    narration: str = ""
    prompt: str = ""
    scene_number: int | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None


class VideoRequest(BaseModel):
    scenes: list[VideoScene]
    voice_filename: str
    music_filename: str | None = None
    sfx_filename: str | None = None
    transition: str = "dissolve"
    motion: bool = True
    director_mode: str = "auto"
    captions_text: str = ""
    subtitle_position: str = "bottom"
    subtitle_font: str = "Arial"


def update_video_job(job_id: str, **changes):
    with video_jobs_lock:
        if job_id in video_jobs:
            video_jobs[job_id].update(changes)


def get_audio_duration(audio_path: Path) -> float:
    result = subprocess.run(
        [str(FFPROBE_EXE), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    duration = float(result.stdout.strip())
    if duration <= 0:
        raise RuntimeError("The selected narration has an invalid duration.")
    return duration


def srt_timestamp(seconds: float) -> str:
    millis = max(0, int(seconds * 1000))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def write_approximate_srt(text: str, duration: float, output_path: Path):
    words = text.split()
    if not words:
        return False
    # Approximate timing based on word count. For exact word sync, a local speech
    # alignment model can be added later without changing the editor API.
    groups = []
    current = []
    for word in words:
        current.append(word)
        if len(current) >= 7 or len(" ".join(current)) >  forty_chars():
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    total_words = sum(len(group) for group in groups)
    cursor = 0.0
    blocks = []
    for index, group in enumerate(groups, start=1):
        segment = duration * (len(group) / total_words)
        end = duration if index == len(groups) else min(duration, cursor + segment)
        blocks.append(f"{index}\n{srt_timestamp(cursor)} --> {srt_timestamp(end)}\n{' '.join(group)}\n")
        cursor = end
    output_path.write_text("\n".join(blocks), encoding="utf-8-sig")
    return True


def forty_chars():
    return 40




def ffmpeg_filter_path(path: Path) -> str:
    # FFmpeg filter arguments require forward slashes and escaped drive colons.
    return path.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")

def choose_scene_motion(scene: dict, index: int) -> str:
    """
    Select a camera movement using scene narration and image prompt.
    Deterministic fallback ensures every scene gets varied movement.
    """

    text = (
        str(scene.get("narration", "")) + " " +
        str(scene.get("prompt", ""))
    ).lower()

    if any(word in text for word in [
        "explosion", "impact", "collision", "eruption",
        "disaster", "shock", "suddenly", "crash"
    ]):
        return "dramatic"

    if any(word in text for word in [
        "face", "person", "human", "eyes", "astronaut",
        "emotional", "fear", "alone"
    ]):
        return "zoom_in"

    if any(word in text for word in [
        "landscape", "mountains", "horizon", "ocean",
        "forest", "city", "wide view"
    ]):
        return "pan"

    if any(word in text for word in [
        "rocket", "tower", "building", "tree", "vertical"
    ]):
        return "tilt"

    if any(word in text for word in [
        "sun", "planet", "earth", "galaxy", "universe",
        "space", "star", "nebula"
    ]):
        return "zoom_out" if index % 2 else "zoom_in"

    # Alternate movements when no scene keywords match.
    movements = [
        "zoom_in",
        "pan",
        "zoom_out",
        "tilt",
        "zoom_in",
        "pan",
    ]

    return movements[index % len(movements)]


def run_video_generation(job_id: str, request_data: dict):
    temp_caption = None
    try:
        if not FFMPEG_EXE.is_file() or not FFPROBE_EXE.is_file():
            raise RuntimeError("FFmpeg or FFprobe is missing. Check /api/video-tools/health.")

        scenes = request_data["scenes"]
        scene_paths = []
        for scene in scenes:
            if scene["kind"] == "image":
                scene_paths.append(("image", safe_media_path(IMAGE_DIR, scene["filename"], {".png"})))
            elif scene["kind"] == "video":
                scene_paths.append(("video", safe_media_path(FOOTAGE_DIR, scene["filename"], VIDEO_EXTENSIONS)))
            else:
                raise ValueError(f"Unsupported scene type: {scene['kind']}")

        narration = safe_media_path(VOICE_DIR, request_data["voice_filename"], {".wav"})
        music_path = safe_media_path(MUSIC_DIR, request_data["music_filename"], AUDIO_EXTENSIONS) if request_data.get("music_filename") else None
        sfx_path = safe_media_path(SFX_DIR, request_data["sfx_filename"], AUDIO_EXTENSIONS) if request_data.get("sfx_filename") else None
        audio_duration = get_audio_duration(narration)
        count = len(scene_paths)
        transition_duration = min(0.65, max(0.25, audio_duration / max(4, count * 3))) if count > 1 else 0
        segment_duration = (audio_duration + transition_duration * (count - 1)) / count
        fps = 30

        update_video_job(job_id, status="running", stage="Preparing scene timeline", progress=4,
                         total_scenes=count, audio_duration=round(audio_duration, 2))
        command = [str(FFMPEG_EXE), "-y", "-hide_banner", "-loglevel", "error"]
        for kind, path in scene_paths:
            if kind == "image":
                command += ["-loop", "1", "-framerate", str(fps), "-t", f"{segment_duration:.4f}", "-i", str(path)]
            else:
                command += ["-stream_loop", "-1", "-t", f"{segment_duration:.4f}", "-i", str(path)]

        narration_index = count
        command += ["-i", str(narration)]
        next_input = count + 1
        music_index = None
        sfx_index = None
        if music_path:
            music_index = next_input
            command += ["-stream_loop", "-1", "-i", str(music_path)]
            next_input += 1
        if sfx_path:
            sfx_index = next_input
            command += ["-i", str(sfx_path)]
            next_input += 1

        filters = []

        motion = bool(request_data.get("motion", True))
        director_mode = request_data.get("director_mode", "auto")

        if director_mode not in ["auto", "off"]:
            director_mode = "auto"

        for index, (kind, _) in enumerate(scene_paths):

            scene = request_data["scenes"][index]

            if kind == "image" and motion:

                if director_mode == "auto":
                    movement = choose_scene_motion(scene, index)
                else:
                    movement = "zoom_in"

                frames = max(1, int(segment_duration * fps))

                # Slightly zoomed source allows smooth camera movement.
                base = (
                    f"[{index}:v]"
                    "scale=1620:2880:force_original_aspect_ratio=increase,"
                    "crop=1620:2880,"
                )

                if movement == "zoom_in":
                    camera = (
                        f"zoompan=z='min(1+0.0008*on,1.16)':"
                        "x='iw/2-(iw/zoom/2)':"
                        "y='ih/2-(ih/zoom/2)'"
                    )

                elif movement == "zoom_out":
                    camera = (
                        f"zoompan=z='max(1.16-0.0008*on,1.0)':"
                        "x='iw/2-(iw/zoom/2)':"
                        "y='ih/2-(ih/zoom/2)'"
                    )

                elif movement == "pan":
                    camera = (
                        "zoompan=z='1.10':"
                        "x='(iw-iw/zoom)*on/"
                        f"{frames}':"
                        "y='ih/2-(ih/zoom/2)'"
                    )

                elif movement == "tilt":
                    camera = (
                        "zoompan=z='1.10':"
                        "x='iw/2-(iw/zoom/2)':"
                        "y='(ih-ih/zoom)*on/"
                        f"{frames}'"
                    )

                else:
                    camera = (
                        "zoompan=z='min(1+0.0012*on,1.18)':"
                        "x='iw/2-(iw/zoom/2)':"
                        "y='ih/2-(ih/zoom/2)'"
                    )

                chain = (
                    base +
                    camera +
                    f":d=1:s=1080x1920:fps={fps},"
                    f"trim=duration={segment_duration:.4f},"
                    "setpts=PTS-STARTPTS"
                )

                update_video_job(
                    job_id,
                    stage=f"AI Director: {movement.replace('_', ' ')} for scene {index + 1}",
                    current_scene=index + 1,
                )

            else:
                chain = (
                    f"[{index}:v]"
                    "scale=1080:1920:force_original_aspect_ratio=increase,"
                    "crop=1080:1920,setsar=1,"
                    f"fps={fps},"
                    f"trim=duration={segment_duration:.4f},"
                    "setpts=PTS-STARTPTS"
                )

            chain += (
                ",eq=contrast=1.04:saturation=1.08,"
                "setsar=1,format=yuv420p,settb=AVTB"
            )

            chain += f"[scene{index}]"

            filters.append(chain)

        transition = request_data.get("transition", "dissolve")
        if transition not in TRANSITIONS:
            transition = "dissolve"
        if count == 1:
            current_label = "scene0"
        else:
            current_label = "scene0"
            for index in range(1, count):
                output_label = f"mix{index}"
                offset = index * segment_duration - index * transition_duration
                filters.append(
                    f"[{current_label}][scene{index}]xfade=transition={transition}:"
                    f"duration={transition_duration:.4f}:offset={offset:.4f}[{output_label}]"
                )
                current_label = output_label

        
        video_chain = (
            f"[{current_label}]"
            f"fade=t=in:st=0:d=0.35,"
            f"fade=t=out:st={max(0, audio_duration - 0.5):.3f}:d=0.5"
            "[vbase]"
        )

        caption_text = (request_data.get("captions_text") or "").strip()

        if caption_text:
            temp_caption = VIDEO_DIR / f".captions_{job_id}.srt"

            if write_approximate_srt(caption_text, audio_duration, temp_caption):
                subtitle_path = ffmpeg_filter_path(temp_caption)

                # Get the selected position from the frontend.
                subtitle_position = request_data.get("subtitle_position", "bottom")

                # Support either a string or an object from the frontend.
                if isinstance(subtitle_position, dict):
                    subtitle_position = (
                        subtitle_position.get("value")
                        or subtitle_position.get("position")
                        or "bottom"
                    )

                subtitle_positions = {
                    "top": "Alignment=8,MarginV=100",
                    "middle": "Alignment=5,MarginV=0",
                    "bottom": "Alignment=2,MarginV=170",
                }

                subtitle_style = subtitle_positions.get(
                    subtitle_position,
                    subtitle_positions["bottom"]
                )

                print("Selected subtitle position:", subtitle_position)

                video_chain += (
                    f";[vbase]subtitles='{subtitle_path}':"
                    f"force_style='FontName={re.sub(r'[^A-Za-z0-9 ]', '', str(request_data.get('subtitle_font') or 'Arial')) or 'Arial'},FontSize=18,"
                    f"PrimaryColour=&H00FFFFFF,"
                    f"OutlineColour=&H80000000,"
                    f"BorderStyle=3,Outline=1,Shadow=0,"
                    f"{subtitle_style}'[outv]"
                )
            else:
                video_chain += ";[vbase]null[outv]"
        else:
            video_chain += ";[vbase]null[outv]"

        filters.append(video_chain)

        audio_filters = [f"[{narration_index}:a]aresample=48000,volume=1.0[narr]"]
        mix_labels = ["[narr]"]
        if music_index is not None:
            music_out = max(0.0, audio_duration - 1.5)
            audio_filters.append(
                f"[{music_index}:a]aresample=48000,volume=0.16,atrim=duration={audio_duration:.4f},"
                f"afade=t=in:st=0:d=1.2,afade=t=out:st={music_out:.3f}:d=1.5[music]"
            )
            mix_labels.append("[music]")
        if sfx_index is not None and count > 1:
            delay_ms = max(0, int((segment_duration - transition_duration / 2) * 1000))
            audio_filters.append(
                f"[{sfx_index}:a]aresample=48000,atrim=duration=2.0,volume=0.45,"
                f"adelay={delay_ms}|{delay_ms}[impact]"
            )
            mix_labels.append("[impact]")
        audio_filters.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2,alimiter=limit=0.95[outa]")
        filters.extend(audio_filters)

        filename = f"shan_cinematic_{uuid4().hex[:10]}.mp4"
        output_path = VIDEO_DIR / filename
        command += [
            "-filter_complex", ";".join(filters),
            "-map", "[outv]", "-map", "[outa]",
            "-t", f"{audio_duration:.4f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats", str(output_path),
        ]

        update_video_job(job_id, stage="Rendering cinematic scenes and transitions", progress=8)
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        for line in process.stdout:
            line = line.strip()
            if line.startswith("out_time_ms="):
                try:
                    elapsed = int(line.split("=", 1)[1]) / 1_000_000
                    percent = min(98, max(8, 8 + int((elapsed / audio_duration) * 90)))
                    update_video_job(job_id, progress=percent, stage="Compositing motion, captions and sound")
                except (ValueError, ZeroDivisionError):
                    pass
        return_code = process.wait()
        if return_code != 0:
            raise RuntimeError(f"FFmpeg exited with code {return_code}. Verify your transition filter and FFmpeg installation.")
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError("FFmpeg finished but no video file was created.")
        update_video_job(job_id, status="completed", stage="Cinematic video generated", progress=100,
                         filename=filename, video_url=f"/api/video/{filename}")
    except Exception as error:
        print("Video generation error:", error)
        update_video_job(job_id, status="failed", stage="Video generation failed", error=str(error))
    finally:
        if temp_caption and temp_caption.exists():
            try:
                temp_caption.unlink()
            except OSError:
                pass


@app.post("/api/generate-video")
def generate_video(request: VideoRequest):
    if not request.scenes:
        raise HTTPException(status_code=400, detail="Select at least one image or video clip.")
    if len(request.scenes) > 40:
        raise HTTPException(status_code=400, detail="Select no more than 40 visual shots.")
    if request.transition not in TRANSITIONS:
        raise HTTPException(status_code=400, detail="Unsupported transition effect.")
    try:
        seen = set()
        for scene in request.scenes:
            key = (scene.kind, scene.filename)
            if key in seen:
                raise ValueError(f"Duplicate scene selected: {scene.filename}")
            seen.add(key)
            if scene.kind == "image":
                safe_media_path(IMAGE_DIR, scene.filename, {".png"})
            elif scene.kind == "video":
                safe_media_path(FOOTAGE_DIR, scene.filename, VIDEO_EXTENSIONS)
            else:
                raise ValueError(f"Unsupported scene type: {scene.kind}")
        safe_media_path(VOICE_DIR, request.voice_filename, {".wav"})
        if request.music_filename:
            safe_media_path(MUSIC_DIR, request.music_filename, AUDIO_EXTENSIONS)
        if request.sfx_filename:
            safe_media_path(SFX_DIR, request.sfx_filename, AUDIO_EXTENSIONS)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    job_id = uuid4().hex
    payload = request.model_dump() if hasattr(request, "model_dump") else request.dict()
    with video_jobs_lock:
        video_jobs[job_id] = {"job_id": job_id, "status": "queued", "stage": "Queued", "progress": 0}
    video_executor.submit(run_video_generation, job_id, payload)
    return {"success": True, "job_id": job_id, "status": "queued"}


@app.get("/api/video-progress/{job_id}")
def get_video_progress(job_id: str):
    with video_jobs_lock:
        job = video_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Video generation job not found.")
        return dict(job)


@app.get("/api/video/{filename}")
def get_video(filename: str):
    if Path(filename).name != filename or not filename.lower().endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid video filename")
    file_path = VIDEO_DIR / filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Video not found")
    return FileResponse(file_path, media_type="video/mp4", filename=filename)


# ============================================================================
# SYSTEM STATUS  (find out what is eating the C: drive / VRAM)
# ============================================================================
@app.get("/api/system/status")
def system_status():
    status = {"disks": {}, "temp_dir": str(TEMP_DIR), "hf_home": os.environ.get("HF_HOME"),
              "torch_home": os.environ.get("TORCH_HOME")}
    for drive in ("C:\\", "X:\\", "/"):
        try:
            usage = shutil.disk_usage(drive)
            status["disks"][drive] = {"free_gb": round(usage.free / 1e9, 1), "total_gb": round(usage.total / 1e9, 1)}
        except OSError:
            pass
    if torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        status["gpu"] = {"name": torch.cuda.get_device_name(0), "free_gb": round(free / 1e9, 2), "total_gb": round(total / 1e9, 2)}
    return status


# ============================================================================
# AUTO STUDIO (topic -> finished Short)  -- see auto_pipeline.py
# ============================================================================
import auto_pipeline  # noqa: E402


def _auto_synth(text: str, speaker: str):
    with tts_lock:
        model = get_tts_model()
        wavs, sample_rate = model.generate_custom_voice(text=text, language="English", speaker=speaker)
    return np.asarray(wavs[0], dtype=np.float32).reshape(-1), sample_rate


def _auto_image(prompt: str, orientation: str) -> str:
    child_id = uuid4().hex
    with image_jobs_lock:
        image_jobs[child_id] = {"job_id": child_id, "status": "queued", "stage": "Queued", "progress": 0}
    run_image_generation(child_id, prompt, orientation)          # runs in the pipeline thread; one image at a time
    with image_jobs_lock:
        job = dict(image_jobs.get(child_id, {}))
    if job.get("status") != "completed":
        raise RuntimeError(job.get("error", "Unknown image error"))
    return job["filename"]


app.include_router(auto_pipeline.create_router(auto_pipeline.Deps(
    synth=_auto_synth,
    gen_image=_auto_image,
    unload_tts=unload_tts_model,
    free_image_vram=comfy_free_memory,
)))
