@echo off
REM Start ComfyUI so its outputs/temp go to X: instead of its default folder on C:.
REM Edit the first line to your ComfyUI folder.
cd /d X:\ShanSpace\software\ComfyUI
python main.py --output-directory X:\ShanSpace\temp\comfy_out --temp-directory X:\ShanSpace\temp\comfy_tmp --lowvram
