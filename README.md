# ShanSpace

ShanSpace is a local video-generation app with a React/Vite frontend and a
FastAPI backend. This repository contains the project source and its sample
assets. Python environments, model downloads, caches, and installed software
are intentionally not included; install or download those on each computer.

## Requirements

- Windows, Python 3.10 or newer, and Node.js 20.19+ or 22.12+
- Git LFS, to download the checked-in sample videos
- FFmpeg available on `PATH`
- Ollama, with the `qwen3:4b` model pulled
- A compatible PyTorch installation and the `qwen-tts` package for TTS
- ComfyUI and its required image-generation checkpoint/workflow for image
  generation

Model downloads and GPU-specific components can be large. Follow the
installation instructions for PyTorch, Ollama, and ComfyUI for the target
computer. The checked-in `assets/` folder contains project sample media; the
downloaded model stores do not.

## Run locally

In PowerShell:

1. Install Git LFS, then clone and download the large sample videos:

   ```powershell
   git lfs install
   git clone https://github.com/shan-RB-16/shanaivid.git
   cd shanaivid
   git lfs pull
   ```

2. Create and activate a Python virtual environment, then install the backend
   dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r backend\requirements.txt
   ```

   Install PyTorch and `qwen-tts` using their instructions if they are not
   installed by the requirements.

3. Install and start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

4. In another PowerShell window, start the backend:

   ```powershell
   cd backend
   python -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```

The frontend is available at <http://localhost:5173> and the API at
<http://127.0.0.1:8000/docs>. Start Ollama and ComfyUI separately when using
features that require them. Set `SHANSPACE_ROOT` if the project should store
its model/cache/temp data somewhere other than the project directory.
