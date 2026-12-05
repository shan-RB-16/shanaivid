"""
FFmpeg render engine.

Why this is different from the old renderer
-------------------------------------------
Old: ONE giant filter graph, every image upscaled to 2160x3840 and held in RAM at the
same time (up to 40 of them)  ->  huge memory commit  ->  Windows "Error 1455".
New: each scene is rendered on its own (small, sequential, low memory) into a short
clip, then ONE light pass joins the clips (xfade), burns captions/effects (ASS),
mixes audio (voice + ducked music + sfx), normalises loudness and encodes.
"""
import re
import shutil
import subprocess
import threading
from collections import deque
from pathlib import Path

from config import FFMPEG_EXE, FFPROBE_EXE, FONT_DIR, FPS, RESOLUTIONS, TEMP_DIR
import subtitles_ass

BUNDLED_FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

QUALITY = {
    "draft":    {"ss": 1.25, "crf": 24, "preset": "ultrafast", "label": "Draft (fastest)"},
    "standard": {"ss": 1.5,  "crf": 19, "preset": "veryfast",  "label": "Standard"},
    "high":     {"ss": 2.0,  "crf": 17, "preset": "fast",      "label": "High (slowest)"},
}

TRANSITION_STYLES = {
    "mixed":  "Fast cuts + effects on key moments (recommended)",
    "cuts":   "Hard cuts only (fastest pacing)",
    "smooth": "Soft dissolves (calm documentary)",
}

MOTIONS = ["zoom_in", "pan_r", "zoom_out", "tilt_up", "pan_l", "tilt_down"]


class Cancelled(Exception):
    pass


# ----------------------------------------------------------------------------- helpers
def _even(x: float) -> int:
    return int(x) // 2 * 2


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [str(FFPROBE_EXE), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, timeout=60, check=True,
    ).stdout.strip()
    return float(out)


_encoder = None


def encoder() -> str:
    """Uses the RTX GPU encoder when available (much faster), else libx264."""
    global _encoder
    if _encoder is None:
        _encoder = "libx264"
        try:
            r = subprocess.run(
                [str(FFMPEG_EXE), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                 "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True, timeout=30)
            if r.returncode == 0:
                _encoder = "h264_nvenc"
        except Exception:
            pass
    return _encoder


def enc_args_intermediate() -> list[str]:
    """Fast, near-lossless encode for the temporary per-scene clips."""
    if encoder() == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-pix_fmt", "yuv420p"]


def enc_args(quality: str) -> list[str]:
    q = QUALITY.get(quality, QUALITY["standard"])
    if encoder() == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(q["crf"]), "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", q["preset"], "-crf", str(q["crf"]), "-pix_fmt", "yuv420p"]


class FFmpegRunner:
    """Runs ffmpeg, keeps the last lines of output so errors are readable, supports cancel."""

    def __init__(self, cancel: threading.Event | None = None):
        self.cancel = cancel or threading.Event()
        self.proc = None

    def run(self, cmd: list[str], cwd: Path | None = None, progress=None, total: float = 0.0):
        if self.cancel.is_set():
            raise Cancelled()
        self.proc = subprocess.Popen(
            cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        tail = deque(maxlen=25)
        for line in self.proc.stdout:
            line = line.strip()
            if line.startswith("out_time_ms=") and progress and total > 0:
                try:
                    progress(min(1.0, int(line.split("=", 1)[1]) / 1_000_000 / total))
                except ValueError:
                    pass
            elif line and "=" not in line[:20]:
                tail.append(line)
            if self.cancel.is_set():
                self.proc.kill()
                raise Cancelled()
        code = self.proc.wait()
        if code != 0:
            raise RuntimeError("FFmpeg failed:\n" + "\n".join(tail))

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()


# ----------------------------------------------------------------------------- fonts
_family_cache: dict[str, str] = {}


def _family(path: Path) -> str:
    key = str(path)
    if key not in _family_cache:
        name = path.stem.split("-")[0]
        try:
            from PIL import ImageFont
            name = ImageFont.truetype(str(path), 20).getname()[0]
        except Exception:
            try:
                from fontTools.ttLib import TTFont
                name = TTFont(str(path), lazy=True)["name"].getDebugName(1) or name
            except Exception:
                pass
        _family_cache[key] = name
    return _family_cache[key]


def list_fonts() -> list[dict]:
    """Fonts offered in the UI: bundled + anything you drop into assets/fonts + common Windows fonts."""
    found: dict[str, dict] = {}
    folders = [BUNDLED_FONT_DIR, FONT_DIR]
    for folder in folders:
        if folder.is_dir():
            for f in sorted(folder.iterdir()):
                if f.suffix.lower() in (".ttf", ".otf"):
                    fam = _family(f)
                    found.setdefault(fam, {"family": fam, "file": str(f), "source": "bundled" if folder == BUNDLED_FONT_DIR else "yours"})
    import os
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for fam, fname in (("Arial Black", "ariblk.ttf"), ("Impact", "impact.ttf"), ("Segoe UI Black", "seguibl.ttf"),
                       ("Bahnschrift", "bahnschrift.ttf"), ("Verdana", "verdanab.ttf"), ("Trebuchet MS", "trebucbd.ttf")):
        p = win / fname
        if p.is_file():
            found.setdefault(_family(p), {"family": _family(p), "file": str(p), "source": "windows"})
    return list(found.values())


def resolve_font(name: str) -> dict:
    fonts = list_fonts()
    for f in fonts:
        if f["family"].lower() == (name or "").lower():
            return f
    if fonts:
        return fonts[0]
    return {"family": name or "Arial", "file": "", "source": "none"}


def _stage_fonts(job_dir: Path, *families: str) -> str:
    fdir = job_dir / "fonts"
    fdir.mkdir(exist_ok=True)
    first = None
    for fam in families:
        font = resolve_font(fam)
        first = first or font["family"]
        if font["file"]:
            shutil.copy(font["file"], fdir / Path(font["file"]).name)
    return first or "Arial"


# ----------------------------------------------------------------------------- motion
def _ease(N: int) -> str:
    p = f"min(1,on/{N})"
    return f"({p}*{p}*(3-2*{p}))"


def _motion(motion: str, N: int) -> tuple[str, str, str]:
    e = _ease(N)
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_out":
        return f"1.18-0.18*{e}", cx, cy
    if motion == "pan_r":
        return "1.12", f"(iw-iw/zoom)*{e}", cy
    if motion == "pan_l":
        return "1.12", f"(iw-iw/zoom)*(1-{e})", cy
    if motion == "tilt_up":
        return "1.12", cx, f"(ih-ih/zoom)*(1-{e})"
    if motion == "tilt_down":
        return "1.12", cx, f"(ih-ih/zoom)*{e}"
    if motion == "punch":
        k = max(2, int(N * 0.35))
        pk = f"min(1,on/{k})"
        return f"1+0.30*(1-pow(1-{pk},3))", cx, cy
    return f"1+0.17*{e}", cx, cy      # zoom_in


# ----------------------------------------------------------------------------- scene clip
def render_clip(scene: dict, out_path: Path, W: int, H: int, fps: int, quality: str, runner: FFmpegRunner):
    length = scene["length"]
    N = max(2, round(length * fps))
    cmd = [str(FFMPEG_EXE), "-y", "-hide_banner", "-loglevel", "error", "-nostats"]
    grade = "eq=contrast=1.06:saturation=1.12,vignette=PI/5.5,noise=alls=4:allf=t,format=yuv420p"
    if scene["kind"] == "image":
        ss = QUALITY.get(quality, QUALITY["standard"])["ss"]
        SW, SH = _even(W * ss), _even(H * ss)
        z, x, y = _motion(scene.get("motion", "zoom_in"), N)
        cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{length:.3f}", "-i", str(scene["path"])]
        vf = (f"scale={SW}:{SH}:force_original_aspect_ratio=increase:flags=lanczos,crop={SW}:{SH},"
              f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps},unsharp=5:5:0.5,{grade}")
    else:
        cmd += ["-stream_loop", "-1", "-t", f"{length:.3f}", "-i", str(scene["path"])]
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},{grade}"
    if scene.get("flash"):
        vf += ",fade=t=in:st=0:d=0.22:color=white"
    cmd += ["-vf", vf, "-an", "-frames:v", str(N), *enc_args_intermediate(), str(out_path)]
    runner.run(cmd)


# ----------------------------------------------------------------------------- compose
def plan_transitions(scenes: list[dict], style: str) -> None:
    """Fills scene['t_in'] (overlap seconds) and scene['trans'] (xfade name) for scenes[1:]."""
    cycle = ["fade", "smoothleft", "fade", "smoothright"]
    for i, sc in enumerate(scenes):
        if i == 0:
            sc["t_in"], sc["trans"] = 0.0, "fade"
            continue
        if style == "cuts":
            sc["t_in"], sc["trans"] = 0.06, "fade"
        elif style == "smooth":
            sc["t_in"], sc["trans"] = 0.45, "fade"
        else:
            sc["t_in"], sc["trans"] = 0.2, cycle[i % len(cycle)]
            if sc.get("role") == "twist":
                sc["t_in"], sc["trans"] = 0.32, "fadewhite"
                sc["flash"] = True
            elif sc.get("role") in ("payoff", "loop") and sc.get("first_of_role"):
                sc["t_in"], sc["trans"] = 0.35, "fade"
    for i, sc in enumerate(scenes):             # a transition cannot be longer than half of either neighbour
        if i:
            sc["t_in"] = min(sc["t_in"], scenes[i - 1]["dur"] * 0.45, sc["dur"] * 0.45)
    for i, sc in enumerate(scenes):
        sc["length"] = sc["dur"] + (sc["t_in"] if i else 0.0)


def compose(job_dir: Path, scenes: list[dict], clip_files: list[Path], narration: Path, music: dict | None,
            sfx: Path | None, ass_name: str, out_path: Path, W: int, H: int, fps: int, total: float,
            quality: str, progress_bar: bool, music_volume: float, runner: FFmpegRunner, progress=None):
    n = len(clip_files)
    cmd = [str(FFMPEG_EXE), "-y", "-hide_banner", "-loglevel", "error", "-nostats"]
    for f in clip_files:
        cmd += ["-i", f.name]
    cmd += ["-i", str(narration)]
    next_i = n + 1
    music_i = sfx_i = None
    if music:
        music_i = next_i
        if music.get("loop"):
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", str(music["path"])]
        next_i += 1
    if sfx:
        sfx_i = next_i
        cmd += ["-i", str(sfx)]

    g = []
    for i in range(n):
        g.append(f"[{i}:v]settb=AVTB,fps={fps},setsar=1,format=yuv420p[v{i}]")
    cur = "v0"
    for i in range(1, n):
        s, t = scenes[i], scenes[i]["t_in"]
        offset = scenes[i]["start"] - t
        g.append(f"[{cur}][v{i}]xfade=transition={s['trans']}:duration={t:.3f}:offset={max(0.0, offset):.3f}[x{i}]")
        cur = f"x{i}"
    g.append(f"[{cur}]ass={ass_name}:fontsdir=fonts[vs]")
    if progress_bar:
        bar_h = max(6, H // 220)
        g.append(f"color=c=white@0.92:s={W}x{bar_h}:r={fps}[bar]")
        g.append(f"[vs][bar]overlay=x='-w+w*t/{total:.3f}':y={int(H * 0.014)}:shortest=1,format=yuv420p[outv]")
    else:
        g.append("[vs]format=yuv420p[outv]")

    stereo = "aformat=sample_rates=48000:channel_layouts=stereo"
    g.append(f"[{n}:a]aresample=48000,{stereo},apad=whole_dur={total:.3f},asplit=2[narr][narrsc]")
    mix = ["[narr]"]
    if music_i is not None:
        fade_out = max(0.0, total - 2.0)
        g.append(f"[{music_i}:a]aresample=48000,{stereo},atrim=duration={total:.3f},asetpts=PTS-STARTPTS,"
                 f"volume={music_volume:.3f},afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out:.3f}:d=2[mus]")
        g.append("[mus][narrsc]sidechaincompress=threshold=0.015:ratio=9:attack=20:release=450:makeup=1[musd]")
        mix.append("[musd]")
    else:
        g.append("[narrsc]anullsink")
    if sfx_i is not None:
        g.append(f"[{sfx_i}:a]aresample=48000,{stereo},atrim=duration={total:.3f},asetpts=PTS-STARTPTS[sfxa]")
        mix.append("[sfxa]")
    g.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,"
             f"loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.97[outa]")

    cmd += ["-filter_complex", ";".join(g), "-map", "[outv]", "-map", "[outa]", "-t", f"{total:.3f}", "-r", str(fps),
            *enc_args(quality), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
            "-progress", "pipe:1", str(out_path)]
    runner.run(cmd, cwd=job_dir, progress=progress, total=total)


# ----------------------------------------------------------------------------- caption style preview
def render_style_preview(style: dict, resolution: str, background: Path | None, job_dir: Path, hook_text: str = "WAIT FOR THE TWIST") -> bytes:
    res = RESOLUTIONS.get(resolution, RESOLUTIONS["1080x1920"])
    W, H = res["w"], res["h"]
    job_dir.mkdir(parents=True, exist_ok=True)
    font_info = resolve_font(style.get("font", "Anton"))
    family = _stage_fonts(job_dir, style.get("font", "Anton"))
    beats = [{"narration": "Black holes can warp time itself and nothing escapes", "start": 0.0, "end": 5.0, "role": "setup", "keyword": "IMPOSSIBLE"}]
    ass = subtitles_ass.build_ass(beats, W, H, 12.0, {**style, "font": family}, hook_text=hook_text, channel_name="@YourChannel",
                                  effects={"hook": True, "keywords": True, "cta": False}, font_file=font_info["file"])
    (job_dir / "p.ass").write_text(ass, encoding="utf-8")
    cmd = [str(FFMPEG_EXE), "-y", "-hide_banner", "-loglevel", "error"]
    if background and background.is_file():
        cmd += ["-loop", "1", "-t", "3", "-i", str(background)]
        base = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
    else:
        cmd += ["-f", "lavfi", "-i", f"gradients=s={W}x{H}:c0=0x0b1026:c1=0x3b1d6e:x0=0:y0=0:x1={W}:y1={H}:d=3"]
        base = ""
    cmd += ["-vf", f"{base}ass=p.ass:fontsdir=fonts,format=rgb24", "-ss", "1.2", "-frames:v", "1", "preview.png"]
    FFmpegRunner().run(cmd, cwd=job_dir)
    return (job_dir / "preview.png").read_bytes()
