# ShanSpace v2 – Auto Studio

Type a topic -> answer 6 questions -> get a finished YouTube Short (script with hook + twist, voice, AI pictures,
animated captions, royalty-free music, sound effects, follow/like end card).

## Install (5 minutes)
1. Back up your current project folder.
2. Copy `backend\*` over your backend folder (replaces `main.py`, adds 6 new files).
3. Copy `frontend\src\*` over your `src` folder (`App.jsx` is patched, `AutoStudio.jsx/.css` are new).
4. Copy the `fonts` folder to `X:\ShanSpace\assets\fonts` (Anton + Archivo Black, both OFL-licensed; add more .ttf files any time).
5. `pip install -r backend\requirements.txt` in your Python env, then run `start_backend.bat` and `start_frontend.bat`.
6. Start Ollama and ComfyUI as usual (use `tools\start_comfyui_on_X.bat` for ComfyUI).
7. Open the app -> **Auto Studio**. Run `python backend\test_pipeline.py` any time to self-test the video engine (no GPU needed).

## What the old project got wrong (all fixed)
| Problem | Cause | Fix |
|---|---|---|
| Subtitle position / font never changed | Frontend never sent `subtitle_position` (or font) to the backend | Sent now (legacy Video Studio) and fully selectable in Auto Studio with live preview |
| Video render crashed with 1 scene and did caption work in a loop | The caption block was indented inside the transition `for` loop | Dedented; new renderer rebuilt anyway |
| **Error 1455 / memory spikes** | Every image was upscaled to 2160x3840 and ALL were held in one FFmpeg graph; TTS model never unloaded; Ollama + TTS + SDXL all resident | Scenes render one at a time (1.5x supersample), joined in one light pass; TTS/Ollama/SDXL are unloaded between stages |
| **C: drive losing ~5 GB per stage** | Caches/temp (HF, Torch, Triton, TEMP, pip) fell back to C:; Windows pagefile growth under memory pressure | `config.py` redirects TEMP/TMP + all caches to X: before anything loads; memory pressure removed (above); see "Still losing space?" |
| Subtitles drifted out of sync | Timing guessed from word count over the whole clip | Voice is recorded per script beat, so every caption and picture uses exact audio timings |
| Only 45/60/90/120 s | Hard-coded list | 30 / 45 / 60 / 75 / 90 / 120 s |
| Vague "FFmpeg exited with code 1" | stderr discarded | Real FFmpeg error text is shown in the UI |
| Music licensing risk | You had to supply tracks yourself | App generates its own music (4 moods) = no licence/Content-ID issues; library mode tracks licences |

## Retention design built into every video
Hook in the first sentence + hook title on screen -> curiosity gap -> mid-video re-hook ("but that's not even the strangest part")
-> twist (pause, riser, boom, white flash, punch-in) -> payoff -> last line flows back into the first (replay loop) -> spoken CTA
asking for follow + a comment -> end card. Also: keyword pops, fast scene changes (~4 s), progress bar, ducked music, -14 LUFS loudness.
No tool can *guarantee* views or subscribers; these are proven patterns, but topic and title still decide most of it. Review the
"claims to double-check" box: a 4B local model can state wrong space facts.

## Still losing space on C:?
Run `tools\diagnose_c_drive.ps1 before`, run one stage, then `diagnose_c_drive.ps1 after` - it prints which folder grew.
Likely remaining culprits: **Ollama models** (set a system env var `OLLAMA_MODELS=X:\ShanSpace\models\ollama`, restart Ollama - the Python
backend cannot do this for it), the **Windows pagefile** (grows when memory is tight; Settings > System > About > Advanced system
settings > Performance > Advanced > Virtual memory: set a custom size e.g. 16-32 GB on X: plus a small one on C:), hibernation
(`powercfg /h off`), and ComfyUI's default output folder (use the .bat above).
