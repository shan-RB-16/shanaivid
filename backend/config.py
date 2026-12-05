"""
ShanSpace central configuration.

IMPORTANT: `import config` must be the FIRST import in main.py (before torch,
transformers, huggingface_hub ...). It redirects every cache / temp folder to X:
so nothing silently fills the C: drive.
"""
import os
import shutil
import tempfile
from pathlib import Path

# ----------------------------------------------------------------------------
# Root folder (override with the SHANSPACE_ROOT environment variable)
# ----------------------------------------------------------------------------
ROOT = Path(os.environ.get("SHANSPACE_ROOT", Path(__file__).resolve().parent.parent))


def _dir(*parts) -> Path:
    path = ROOT.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


TEMP_DIR = _dir("temp")
CACHE_DIR = _dir("cache")

# ----------------------------------------------------------------------------
# Redirect caches / temp to X:  (fixes "C: drive keeps losing space")
# ----------------------------------------------------------------------------
for _var in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_var] = str(TEMP_DIR)
tempfile.tempdir = str(TEMP_DIR)

os.environ["HF_HOME"] = str(ROOT / "models" / "tts" / "huggingface")   # your existing hub
os.environ["HF_HUB_CACHE"] = str(Path(os.environ["HF_HOME"]) / "hub")
os.environ["TRANSFORMERS_CACHE"] = os.environ["HF_HUB_CACHE"]
os.environ["TORCH_HOME"] = str(_dir("cache", "torch"))
os.environ["XDG_CACHE_HOME"] = str(_dir("cache", "xdg"))
os.environ["TRITON_CACHE_DIR"] = str(_dir("cache", "triton"))
os.environ["TORCHINDUCTOR_CACHE_DIR"] = str(_dir("cache", "inductor"))
os.environ["NUMBA_CACHE_DIR"] = str(_dir("cache", "numba"))
os.environ["MPLCONFIGDIR"] = str(_dir("cache", "matplotlib"))
os.environ["PIP_CACHE_DIR"] = str(_dir("cache", "pip"))
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

# ----------------------------------------------------------------------------
# Asset folders (same locations your current app already uses)
# ----------------------------------------------------------------------------
VOICE_DIR = _dir("assets", "voices")
IMAGE_DIR = _dir("assets", "images")
VIDEO_DIR = _dir("assets", "videos")
FOOTAGE_DIR = _dir("assets", "footage")
MUSIC_DIR = _dir("assets", "music")
SFX_DIR = _dir("assets", "sound_effects")
FONT_DIR = _dir("assets", "fonts")
GENERATED_AUDIO_DIR = _dir("assets", "generated_audio")   # procedural music / sfx (royalty-free by construction)

# ----------------------------------------------------------------------------
# FFmpeg
# ----------------------------------------------------------------------------
_DEFAULT_FFMPEG_DIR = Path(
    r"X:\ShanSpace\software\ffmpeg\ffmpeg-9.0.2-essentials_build\ffmpeg-9.0.2-essentials_build\bin"
)
FFMPEG_DIR = Path(os.environ.get("FFMPEG_DIR", _DEFAULT_FFMPEG_DIR))


def _exe(name: str) -> Path:
    candidate = FFMPEG_DIR / (name + (".exe" if os.name == "nt" else ""))
    if candidate.is_file():
        return candidate
    found = shutil.which(name)
    return Path(found) if found else candidate


FFMPEG_EXE = _exe("ffmpeg")
FFPROBE_EXE = _exe("ffprobe")

# ----------------------------------------------------------------------------
# Models / services
# ----------------------------------------------------------------------------
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:4b")
COMFYUI_URL = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188")
TTS_MODEL_NAME = "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice"
IMAGE_CHECKPOINT = "sd_xl_base_1.0.safetensors"

# ----------------------------------------------------------------------------
# Video options offered in the UI
# ----------------------------------------------------------------------------
DURATIONS = [30, 45, 60, 75, 90, 120]

RESOLUTIONS = {
    "1080x1920": {"w": 1080, "h": 1920, "label": "Shorts 1080x1920 (recommended)", "orientation": "portrait"},
    "720x1280":  {"w": 720,  "h": 1280, "label": "Shorts 720x1280 (fast draft)",   "orientation": "portrait"},
    "1440x2560": {"w": 1440, "h": 2560, "label": "Shorts 1440x2560 (2K, slow)",    "orientation": "portrait"},
    "1920x1080": {"w": 1920, "h": 1080, "label": "Landscape 1920x1080",            "orientation": "landscape"},
    "1080x1080": {"w": 1080, "h": 1080, "label": "Square 1080x1080",               "orientation": "square"},
}

FPS = 30
