
param(
    [ValidateSet("ollama", "backend", "frontend", "comfyui")]
    [string]$Service
)

$Root = $PSScriptRoot
$env:SHANSPACE_ROOT = $Root

if ($Service) {
    switch ($Service) {
        "ollama" {
            ollama serve
        }
        "backend" {
            $Python = Join-Path $Root ".venv\Scripts\python.exe"
            if (-not (Test-Path $Python)) {
                $Python = Join-Path $Root "venvs\tts\Scripts\python.exe"
            }
            Set-Location "$Root\backend"
            if (Test-Path $Python) {
                & $Python -m uvicorn main:app --host 127.0.0.1 --port 8000
            }
            else {
                python -m uvicorn main:app --host 127.0.0.1 --port 8000
            }
        }
        "frontend" {
            Set-Location "$Root\frontend"
            npm run dev
        }
        "comfyui" {
            Set-Location "$Root\software\comfyui\ComfyUI_windows_portable"
            & ".\run_nvidia_gpu.bat"
        }
    }
    exit
}

Write-Host "Starting ShanSpace..." -ForegroundColor Cyan

# Start Ollama only if it is not running
try {
    Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null
    Write-Host "Ollama already running."
}
catch {
    Start-Process powershell.exe -ArgumentList `
        "-NoExit -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Service ollama"
}

# Start other services
foreach ($name in @("backend", "frontend", "comfyui")) {
    Start-Process powershell.exe -ArgumentList `
        "-NoExit -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Service $name"
}

Write-Host ""
Write-Host "ShanSpace startup commands launched!" -ForegroundColor Green
Write-Host "Dashboard: http://localhost:5173"
Write-Host "ComfyUI:   http://127.0.0.1:8188"
Write-Host "Backend:   http://127.0.0.1:8000/docs"
