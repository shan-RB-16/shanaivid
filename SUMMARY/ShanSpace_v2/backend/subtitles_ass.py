"""
ASS subtitle + on-screen effect builder.

One .ass file carries EVERYTHING that is drawn as text on the video:
  * word-by-word highlighted captions (font / size / colours / position selectable)
  * the opening hook title
  * keyword pops on key beats
  * the 'FOLLOW' nudge in the middle and the end-card call to action
  * optional channel watermark
ASS is rendered by FFmpeg's libass, so it is fast and looks the same everywhere.
"""
import re
from pathlib import Path

# vertical anchor of the caption block, as a fraction of video height (centre of text)
POSITIONS = {
    "top":    {"label": "Top",                       "y": 0.10},
    "upper":  {"label": "Upper third",               "y": 0.24},
    "middle": {"label": "Middle",                    "y": 0.50},
    "lower":  {"label": "Lower third (Shorts-safe)", "y": 0.70},
    "bottom": {"label": "Bottom",                    "y": 0.90},
}

DEFAULT_STYLE = {
    "position": "lower",
    "font": "Anton",
    "size": 1.0,               # multiplier
    "color": "#FFFFFF",
    "highlight": "#FFD400",
    "outline_color": "#000000",
    "outline": 1.0,            # multiplier
    "uppercase": True,
    "box": False,
    "words_per_line": 3,
}


def _bgr(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _t(seconds: float) -> str:
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


_font_cache: dict = {}


def _text_w(font_file: str, text: str, size: float) -> float:
    """Real rendered width of `text` at `size` px (PIL if available, else a safe estimate)."""
    try:
        from PIL import ImageFont
        font = _font_cache.get(font_file)
        if font is None:
            font = _font_cache[font_file] = ImageFont.truetype(font_file, 100)
        return font.getlength(text) * size / 100.0
    except Exception:
        return len(text) * size * 0.62


def _fit(font_file: str, text: str, base: int, max_w: float, overshoot: float = 1.1):
    """Returns (text_with_line_breaks, font_size) that fits max_w; splits long text into 2 lines."""
    def size_for(t):
        w1 = _text_w(font_file, t, 1.0) * overshoot
        return int(min(base, max_w / w1)) if w1 else base
    one = size_for(text)
    words = text.split()
    if one >= base * 0.72 or len(words) < 3:
        return text, max(10, one)
    half = len(words) // 2
    a, b = " ".join(words[:half]), " ".join(words[half:])
    longest = a if _text_w(font_file, a, 1) >= _text_w(font_file, b, 1) else b
    return f"{a}\\N{b}", max(10, size_for(longest))


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _word_timings(beats: list[dict]) -> list[dict]:
    """beats carry exact start/end from the narration audio. Words inside a beat are
    spread proportionally to their length (+ a pause weight on punctuation)."""
    words = []
    for beat in beats:
        tokens = beat["narration"].split()
        if not tokens:
            continue
        weights = [len(re.sub(r"\W", "", w)) + 2 + (3 if w[-1] in ",;:" else 0) + (5 if w[-1] in ".!?" else 0) for w in tokens]
        speech_start, speech_end = beat.get("speech_start", beat["start"]), beat.get("speech_end", beat["end"])
        total = sum(weights)
        cursor = speech_start
        for token, weight in zip(tokens, weights):
            span = (speech_end - speech_start) * weight / total
            words.append({"text": token, "start": cursor, "end": cursor + span, "beat_end": speech_end})
            cursor += span
    return words


def _phrases(words: list[dict], per_line: int, max_chars: int) -> list[list[dict]]:
    phrases, current = [], []
    for w in words:
        current.append(w)
        chars = len(" ".join(x["text"] for x in current))
        ends_sentence = w["text"][-1] in ".!?,;:"
        if len(current) >= per_line or chars >= max_chars or (ends_sentence and len(current) >= 2):
            phrases.append(current)
            current = []
    if current:
        phrases.append(current)
    return phrases


def build_ass(
    beats: list[dict],
    width: int,
    height: int,
    total_duration: float,
    style: dict | None = None,
    hook_text: str = "",
    channel_name: str = "",
    effects: dict | None = None,
    font_family_for_overlays: str | None = None,
    font_file: str = "",
) -> str:
    st = {**DEFAULT_STYLE, **(style or {})}
    fx = {"hook": True, "keywords": True, "cta": True, **(effects or {})}
    family = st["font"]
    overlay_font = font_family_for_overlays or family
    portrait = height >= width
    unit = width if portrait else height * 0.72       # keeps landscape text readable
    size = int(unit * 0.082 * float(st["size"]))
    outline = max(1, int(size * 0.075 * float(st["outline"])))
    sample = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if st["uppercase"] else "abcdefghijklmnopqrstuvwxyz"
    per_char = _text_w(font_file, sample, 1.0) / len(sample) if font_file else 0.6
    usable = width * (0.80 if st["box"] else 0.88)
    max_chars = int(max(8, min(24 if portrait else 40, usable / (size * per_char))))
    pos = POSITIONS.get(st["position"], POSITIONS["lower"])
    cap_y = int(height * pos["y"])
    border_style = 3 if st["box"] else 1
    back = _bgr("#000000", 0x55)

    hook_size, kw_size, pill_size = int(unit * 0.115), int(unit * 0.125), int(unit * 0.058)

    def style_line(name, font, sz, primary, outline_c, back_c, bstyle, outl, shadow, align):
        return (f"Style: {name},{font},{sz},{primary},&H000000FF,{outline_c},{back_c},-1,0,0,0,100,100,1,0,"
                f"{bstyle},{outl},{shadow},{align},40,40,40,1")

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        style_line("Cap", family, size, _bgr(st["color"]), _bgr(st["outline_color"]), back, border_style,
                   outline if not st["box"] else int(size * 0.18), 2, 5),
        style_line("Hook", overlay_font, hook_size, _bgr("#FFFFFF"), _bgr("#000000"), back, 1, int(hook_size * 0.08), 3, 5),
        style_line("Key", overlay_font, kw_size, _bgr(st["highlight"]), _bgr("#000000"), back, 1, int(kw_size * 0.07), 3, 5),
        style_line("Pill", overlay_font, pill_size, _bgr("#FFFFFF"), _bgr("#E11D2E"), _bgr("#E11D2E"), 3, int(pill_size * 0.45), 0, 5),
        style_line("Mark", overlay_font, int(unit * 0.036), _bgr("#FFFFFF", 0x70), _bgr("#000000", 0x90), back, 1, 2, 0, 7),
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    def ev(layer, start, end, style_name, text):
        lines.append(f"Dialogue: {layer},{_t(start)},{_t(end)},{style_name},,0,0,0,,{text}")

    # -------- captions (word highlight) --------
    words = _word_timings(beats)
    hi, base = _bgr(st["highlight"]), _bgr(st["color"])
    phrase_list = _phrases(words, int(st["words_per_line"]), max_chars)
    for p_idx, phrase in enumerate(phrase_list):
        next_phrase_start = phrase_list[p_idx + 1][0]["start"] if p_idx + 1 < len(phrase_list) else None
        shown = [(_escape(w["text"].upper() if st["uppercase"] else w["text"])) for w in phrase]
        for i, w in enumerate(phrase):
            parts = []
            for j, token in enumerate(shown):
                parts.append(f"{{\\1c{hi if j == i else base}}}{token}")
            text = " ".join(parts)
            start = w["start"]
            end = phrase[i + 1]["start"] if i + 1 < len(phrase) else min(w["end"] + 0.18, w["beat_end"] + 0.25)
            if next_phrase_start is not None and i + 1 == len(phrase):
                end = min(end, next_phrase_start)          # never overlap the next caption
            if end <= start + 0.04:
                end = start + 0.08
            pop = "\\fscx86\\fscy86\\t(0,110,\\fscx100\\fscy100)" if i == 0 else ""
            ev(1, start, end, "Cap", f"{{\\an5\\pos({width // 2},{cap_y})\\fad(0,0){pop}}}{text}")

    # keep overlays out of the caption zone
    def free_y(candidates):
        for c in candidates:
            if abs(c - pos["y"]) > 0.14:
                return int(height * c)
        return int(height * candidates[-1])

    # -------- hook title --------
    if fx["hook"] and hook_text:
        hy = free_y([0.14, 0.30, 0.62])
        txt, hs = _fit(font_file, _escape(hook_text.upper()), hook_size, width * 0.88)
        ev(3, 0.0, min(2.9, total_duration * 0.35), "Hook",
           f"{{\\fs{hs}\\an5\\pos({width // 2},{hy})\\fad(60,260)\\fscx60\\fscy60\\t(0,180,\\fscx108\\fscy108)\\t(180,320,\\fscx100\\fscy100)}}{txt}")

    # -------- keyword pops --------
    hook_y_used = free_y([0.14, 0.30, 0.62]) if (fx["hook"] and hook_text) else -1
    if fx["keywords"]:
        hook_frac = hook_y_used / height if hook_y_used > 0 else -1
        ky = next((int(height * c) for c in (0.36, 0.30, 0.62, 0.20, 0.78)
                   if abs(c - pos["y"]) > 0.14 and abs(c - hook_frac) > 0.12), int(height * 0.62))
        for beat in beats:
            kw = beat.get("keyword", "").strip()
            if kw and beat.get("role") != "hook":
                s = beat.get("speech_start", beat["start"]) + 0.12
                e = min(s + 1.25, beat["end"] + 0.2)
                ktxt, ks = _fit(font_file, _escape(kw), kw_size, width * 0.84, 1.15)
                ev(4, s, e, "Key",
                   f"{{\\fs{ks}\\an5\\pos({width // 2},{ky})\\fad(40,160)\\fscx40\\fscy40\\t(0,150,\\fscx112\\fscy112)\\t(150,260,\\fscx100\\fscy100)\\frz-3}}{ktxt}")

    # -------- follow nudge + end card --------
    pill_y = free_y([0.20, 0.34, 0.62])

    def pill(start, end, y, text, layer=5):
        ptxt, ps = _fit(font_file, text, pill_size, width * 0.70, 1.1)
        ev(layer, start, end, "Pill",
           f"{{\\fs{ps}\\an5\\pos({width // 2},{y})\\fad(100,180)\\fscx50\\fscy50\\t(0,200,\\fscx110\\fscy110)\\t(200,360,\\fscx100\\fscy100)}}{ptxt}")

    if fx["cta"] and total_duration > 20:
        s = total_duration * 0.46
        pill(s, s + 2.6, pill_y, "FOLLOW FOR MORE SPACE")
    if fx["cta"]:
        s = max(0.0, total_duration - 2.6)
        pill(s, total_duration, int(height * 0.40), "FOLLOW FOR PART 2")
        pill(s + 0.35, total_duration, int(height * 0.40) + int(pill_size * 2.6), "LIKE - COMMENT - SUBSCRIBE", 6)

    if channel_name.strip():
        ev(2, 0, total_duration, "Mark", f"{{\\an7\\pos({int(width * 0.04)},{int(height * 0.035)})}}{_escape(channel_name.strip())}")

    return "\n".join(lines) + "\n"


def build_srt(beats: list[dict], uppercase: bool = False) -> str:
    """Plain SRT (phrase level) for uploading real captions to YouTube."""
    words = _word_timings(beats)
    out = []
    for i, phrase in enumerate(_phrases(words, 6, 38), start=1):
        txt = " ".join(w["text"] for w in phrase)
        if uppercase:
            txt = txt.upper()
        a, b = phrase[0]["start"], phrase[-1]["end"]

        def ts(x):
            ms = int(round(x * 1000))
            h, ms = divmod(ms, 3600000)
            m, ms = divmod(ms, 60000)
            s, ms = divmod(ms, 1000)
            return f"{h:02}:{m:02}:{s:02},{ms:03}"

        out.append(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n")
    return "\n".join(out)
