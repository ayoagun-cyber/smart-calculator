# Starts the backend locally using a model on THIS machine through Ollama.
# No API key, no cost, and questions never leave your computer.
# One-time setup:  winget install Ollama.Ollama   then   ollama pull qwen2.5:3b
# Usage (from the backend folder, with your conda env active):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backend-ollama.ps1

$env:LLM_PROVIDER = "ollama"
if (-not $env:LLM_MODEL) { $env:LLM_MODEL = "qwen2.5:3b" }
if (-not $env:OLLAMA_URL) { $env:OLLAMA_URL = "http://localhost:11434" }

try {
    Invoke-RestMethod -Uri "$env:OLLAMA_URL/api/tags" -TimeoutSec 3 | Out-Null
} catch {
    Write-Warning "Ollama isn't answering at $env:OLLAMA_URL. Start the Ollama app, or the assistant will fall back to the basic rules engine."
}

Write-Host "AI Assistant using local model $env:LLM_MODEL via Ollama"
python -m uvicorn app.main:app --reload --port 8000
