
import torch
import soundfile as sf
from pathlib import Path
from qwen_tts import Qwen3TTSModel

MODEL = "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice"

OUTPUT = Path(r"X:\ShanSpace\assets\voices\shan_test_voice.wav")

print("Loading Qwen3-TTS on RTX 4060...")

model = Qwen3TTSModel.from_pretrained(
    MODEL,
    device_map="cuda:0",
    dtype=torch.bfloat16,
)

print("Generating cinematic narration...")

text = (
    "Imagine looking up at Saturn tonight. "
    "Its magnificent rings stretch across millions of kilometres. "
    "But what if, in a single moment, they vanished?"
)

wavs, sample_rate = model.generate_custom_voice(
    text=text,
    language="English",
    speaker="Ryan",
    instruct=(
        "Speak like a professional space documentary narrator. "
        "Use a deep, cinematic, expressive voice with suspense, "
        "clear pronunciation and natural pauses."
    ),
)

sf.write(OUTPUT, wavs[0], sample_rate)

print("Voice generation complete!")
print("Saved to:", OUTPUT)
print("Sample rate:", sample_rate)
	