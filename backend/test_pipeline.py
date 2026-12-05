"""
Self-test with FAKE voice + images (no GPU, no Ollama needed).
Run:  python test_pipeline.py      -> renders a real MP4 using the whole new pipeline.
"""
import os, sys, time, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from fastapi.testclient import TestClient
from fastapi import FastAPI

os.environ.setdefault("SHANSPACE_ROOT", "/tmp/ss_test")
import config
import auto_pipeline
from auto_pipeline import Deps, create_router

DURATION = int(os.environ.get("TEST_DURATION", "30"))
SR = 24000

def fake_script(topic, duration):
    lines = [
        ("hook", "Something just broke the rules of physics.", "BREAKING"),
        ("setup", "Deep inside a galaxy far away, a star vanished overnight.", ""),
        ("setup", "Astronomers pointed every telescope at the empty sky.", "VANISHED"),
        ("escalate", "But that is not even the strangest part.", ""),
        ("escalate", "The light kept arriving for years afterwards.", ""),
        ("twist", "The star never died, it was swallowed whole.", "SWALLOWED"),
        ("payoff", "A black hole ate it faster than anything ever recorded.", ""),
        ("loop", "And that is how the universe breaks the rules again.", ""),
    ]
    return {"title": "The Star That Vanished", "hook_text": "IT JUST VANISHED", "cta": "Follow for part two and comment your theory.",
            "description": "A star vanished.", "hashtags": ["#shorts", "#space"], "claims_to_verify": ["black hole feeding rates"],
            "beats": [{"role": r, "narration": n, "visual": f"space scene {i}", "keyword": k} for i, (r, n, k) in enumerate(lines)],
            "topic": topic, "word_count": 70}

def fake_synth(text, speaker):
    words = len(text.split())
    dur = words * 0.36
    t = np.arange(int(dur * SR)) / SR
    env = (np.sin(2 * np.pi * 3.1 * t) > -0.6).astype(np.float32) * 0.6 + 0.2
    wav = (np.sin(2 * np.pi * 140 * t) * 0.3 + np.sin(2 * np.pi * 420 * t) * 0.15) * env
    return np.concatenate([np.zeros(int(0.2 * SR)), wav, np.zeros(int(0.3 * SR))]).astype(np.float32), SR

counter = {"n": 0}
def fake_image(prompt, orientation):
    counter["n"] += 1
    rnd = random.Random(counter["n"])
    w, h = (832, 1216) if orientation == "portrait" else (1216, 832)
    img = Image.new("RGB", (w, h), (5, 6, 18))
    d = ImageDraw.Draw(img)
    for _ in range(300):
        x, y, r = rnd.randrange(w), rnd.randrange(h), rnd.choice([1, 1, 2, 3])
        d.ellipse([x, y, x + r, y + r], fill=(255, 255, 255))
    cx, cy, R = rnd.randrange(w // 4, 3 * w // 4), rnd.randrange(h // 4, 3 * h // 4), rnd.randrange(120, 260)
    col = [(200, 90, 40), (60, 120, 220), (180, 60, 200), (60, 200, 150)][counter["n"] % 4]
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=col)
    img = img.filter(ImageFilter.GaussianBlur(2))
    name = f"fake_{counter['n']:03d}.png"
    img.save(config.IMAGE_DIR / name)
    return name

app = FastAPI()
app.include_router(create_router(Deps(synth=fake_synth, gen_image=fake_image, generate_script=fake_script, unload_llm=lambda: None)))
client = TestClient(app)

if __name__ == "__main__":
    opts = client.get("/api/auto/options").json()
    print("encoder:", opts["encoder"], "| fonts:", [f["family"] for f in opts["fonts"]])
    body = {"topic": "Vanishing star", "duration": 30, "resolution": os.environ.get("TEST_RES", "720x1280"), "review_script": True,
            "quality": os.environ.get("TEST_Q","draft"), "channel_name": "@ShanSpace",
            "subtitles": {"position": os.environ.get("TEST_POS", "lower"), "font": os.environ.get("TEST_FONT", "Anton")}}
    job = client.post("/api/auto/start", json=body).json()["job_id"]
    t0 = time.time()
    while True:
        j = client.get(f"/api/auto/job/{job}").json()
        print(f"{time.time()-t0:5.1f}s {j['status']:16} {j['progress']:3}%  {j['stage']}")
        if j["status"] == "awaiting_review":
            client.post(f"/api/auto/job/{job}/continue", json={})
        if j["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(1.5)
    if j["status"] != "completed":
        print("ERROR:", j.get("error")); sys.exit(1)
    print("OK ->", config.VIDEO_DIR / j["filename"], "| warnings:", j["warnings"])
