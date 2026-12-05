"""
Retention-focused script writer for space Shorts (runs on local Ollama / Qwen3).

One LLM call returns a *structured* script:
    hook -> setup -> escalate (re-hook) -> twist -> payoff -> loop line -> CTA
Every beat carries its own narration, image prompt and optional on-screen keyword,
so voice, pictures, subtitles and sound effects can all be synchronised later.
"""
import json
import re
import requests

from config import OLLAMA_URL, OLLAMA_MODEL

WORDS_PER_SECOND = 2.45          # natural documentary pace incl. pauses
MAX_BEATS = 32

STYLE_SUFFIX = (
    "photorealistic, cinematic space photography, ultra detailed, dramatic lighting, "
    "deep contrast, vertical composition, no text, no watermark"
)

ROLES = {"hook", "setup", "escalate", "twist", "payoff", "loop", "cta"}


def plan_for(duration: int) -> dict:
    total_words = int(duration * WORDS_PER_SECOND)
    beats = max(6, min(MAX_BEATS, round(duration / 4.0)))
    return {"words": total_words, "beats": beats, "words_per_beat": max(6, round(total_words / beats))}


def clean_for_tts(text: str) -> str:
    text = re.sub(r"[*_#`>~\[\]{}]", "", text or "")
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text and text[-1] not in ".!?":
        text += "."
    return text


def _build_prompt(topic: str, duration: int, plan: dict, note: str = "") -> str:
    return f"""You write viral YouTube Shorts scripts for a SPACE & ASTRONOMY channel.

TOPIC: {topic}
LENGTH: about {plan['words']} spoken words in total ({duration} seconds), split into exactly {plan['beats']} beats.
Each beat is ONE short spoken sentence of about {plan['words_per_beat']} words.

STRUCTURE (follow in order):
1. Beat 1, role "hook": a shocking claim or a question that makes people stop scrolling. Under 14 words. No greeting. Never start with "Did you know".
2. role "setup": 1-2 beats giving the surprising context. Open a curiosity gap (promise something big is coming).
3. role "escalate": beats that raise the stakes. Around 40% of the way include a re-hook such as "But that is not even the strangest part."
4. role "twist": around 65-75% of the way a real plot twist that flips what the viewer believed.
5. role "payoff": 1-2 beats that deliver the answer or the mind-blowing scale.
6. role "loop": the LAST content beat must end with words that flow naturally back into beat 1, so the video feels like it replays.
Keep sentences short and spoken. Use "you". Use concrete numbers and comparisons people can picture.

ACCURACY RULES: use only well-established facts. If something is uncertain write "scientists think" or "may". Never invent missions, dates, names or statistics.

ALSO RETURN:
- "title": a curiosity title under 60 characters.
- "hook_text": 2-5 UPPERCASE words shown on screen at the start.
- "cta": one spoken closing line under 12 words that asks viewers to follow for part two AND to comment an opinion.
- "description": 2 sentences for the YouTube description.
- "hashtags": 5 hashtags including #shorts and #space.
- "claims_to_verify": 2-4 factual claims from your script a human should double check.

For each beat give:
- "role": one of hook, setup, escalate, twist, payoff, loop
- "narration": the spoken sentence (plain text, no markdown, no emojis)
- "visual": a detailed standalone image-generation prompt (subject, environment, camera angle, lighting). Different composition for every beat. Never include text or logos.
- "keyword": optional 1-2 UPPERCASE words to pop on screen for this beat (empty string if none)

{note}
Return ONLY valid JSON in exactly this shape:
{{"title":"","hook_text":"","cta":"","description":"","hashtags":[""],"claims_to_verify":[""],
"beats":[{{"role":"hook","narration":"","visual":"","keyword":""}}]}} /no_think"""


# def _call_ollama(prompt: str, keep_alive: str = "2m") -> dict:
#     response = requests.post(
#         OLLAMA_URL,
#         json={
#             "model": OLLAMA_MODEL,
#             "prompt": prompt,
#             "stream": False,
#             "format": "json",
#             "keep_alive": keep_alive,
#             "options": {"temperature": 0.8, "num_ctx": 6144},
#         },
#         timeout=600,
#     )
#     if not response.ok:
#         raise RuntimeError(f"Ollama error {response.status_code}: {response.text[:300]}")
#     response.raise_for_status()
#     raw = response.json().get("response", "")
#     raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
#     return json.loads(raw)



def _call_ollama(prompt: str, keep_alive: str = "2m") -> dict:
    last_error = ""
    for attempt in range(3):
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "think": False,
                "keep_alive": keep_alive,
                "options": {
                    "temperature": 0.7,
                    "top_p": 0.9,
                    "repeat_penalty": 1.15,
                    "num_ctx": 6144,
                    "num_predict": 2500,
                    "seed": attempt * 7 + 1,
                },
            },
            timeout=600,
        )
        if response.ok:
            raw = response.json().get("response", "")
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
            return json.loads(raw)
        last_error = response.text[:300]
    raise RuntimeError(f"Ollama failed 3 times: {last_error}")

def unload_ollama_model():
    """Frees the VRAM used by Qwen3 so TTS / image models have room (8 GB GPU)."""
    try:
        requests.post(OLLAMA_URL, json={"model": OLLAMA_MODEL, "prompt": "", "keep_alive": 0}, timeout=15)
    except requests.RequestException:
        pass


def _normalise(data: dict, plan: dict) -> dict:
    beats = []
    for item in data.get("beats", []):
        if not isinstance(item, dict):
            continue
        narration = clean_for_tts(str(item.get("narration", "")))
        visual = str(item.get("visual", "")).strip()
        if not narration:
            continue
        role = str(item.get("role", "setup")).lower().strip()
        beats.append({
            "role": role if role in ROLES else "setup",
            "narration": narration,
            "visual": visual or f"Cinematic space scene illustrating: {narration}",
            "keyword": re.sub(r"[^A-Za-z0-9 ?!']", "", str(item.get("keyword", ""))).upper().strip()[:22],
        })
    beats = beats[:MAX_BEATS]
    if len(beats) < 4:
        raise ValueError("The model returned too few beats.")

    beats[0]["role"] = "hook"
    for beat in beats:
        if beat["role"] == "cta":
            beat["role"] = "payoff"
    # guarantee a twist exists (about 70% in) so the sound/visual effects have an anchor
    if not any(b["role"] == "twist" for b in beats):
        beats[min(len(beats) - 2, max(2, int(len(beats) * 0.7)))]["role"] = "twist"

    hashtags = [str(t) if str(t).startswith("#") else f"#{t}" for t in data.get("hashtags", []) if str(t).strip()]
    for must in ("#shorts", "#space"):
        if must not in [h.lower() for h in hashtags]:
            hashtags.append(must)

    return {
        "title": str(data.get("title", "")).strip()[:90] or "Space Mystery",
        "hook_text": re.sub(r"[^A-Za-z0-9 ?!']", "", str(data.get("hook_text", ""))).upper().strip()[:40]
                     or beats[0]["narration"].upper()[:30],
        "cta": clean_for_tts(str(data.get("cta", ""))) or "Follow for part two, and comment what you think.",
        "description": str(data.get("description", "")).strip(),
        "hashtags": hashtags[:8],
        "claims_to_verify": [str(c) for c in data.get("claims_to_verify", []) if str(c).strip()][:5],
        "beats": beats,
    }


def generate_script(topic: str, duration: int) -> dict:
    """Returns the normalised script dict. Raises RuntimeError with a readable message on failure."""
    topic = topic.strip()
    plan = plan_for(duration)
    note = ""
    last_error = None
    best = None
    for attempt in range(3):
        try:
            data = _normalise(_call_ollama(_build_prompt(topic, duration, plan, note)), plan)
        except (ValueError, json.JSONDecodeError) as error:
            last_error = error
            note = "IMPORTANT: your previous answer was not valid or too short. Return complete valid JSON."
            continue
        except requests.RequestException as error:
            raise RuntimeError(f"Ollama is not reachable ({error}). Start Ollama and check that {OLLAMA_MODEL} is installed.")
        words = sum(len(b["narration"].split()) for b in data["beats"])
        data["word_count"] = words
        best = data
        if 0.75 * plan["words"] <= words <= 1.3 * plan["words"]:
            break
        note = (f"IMPORTANT: last time you wrote {words} words. The target is {plan['words']} words "
                f"in {plan['beats']} beats. Fix the length.")
    if best is None:
        raise RuntimeError(f"Script generation failed: {last_error}")
    best["topic"] = topic
    best["duration_target"] = duration
    return best


def full_prompt_for_image(beat_visual: str) -> str:
    return f"{beat_visual.strip().rstrip('.')}. {STYLE_SUFFIX}"
