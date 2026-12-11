# Starts the backend locally with the Claude API key pulled from Bitwarden.
# The key lives only in your encrypted vault and in this process's memory, never on disk.
# Usage (from the backend folder, with your conda env active):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backend.ps1
# -NoProfile matters: without it the new PowerShell re-activates conda's base env.

$ItemName = "smart-calculator-anthropic"   # the Bitwarden item that holds the key in its Password field

if (-not (Get-Command bw -ErrorAction SilentlyContinue)) {
    Write-Error "Bitwarden CLI (bw) not found. Install it with: winget install Bitwarden.CLI"
    exit 1
}

# Unlock the vault (asks for your master password) unless this terminal is already unlocked.
if (-not $env:BW_SESSION) {
    $env:BW_SESSION = bw unlock --raw
    if (-not $env:BW_SESSION) { Write-Error "Vault not unlocked."; exit 1 }
}
bw sync | Out-Null

$env:ANTHROPIC_API_KEY = bw get password $ItemName
if (-not $env:ANTHROPIC_API_KEY) {
    Write-Error "Could not read '$ItemName' from Bitwarden. Check the item name."
    exit 1
}

try {
    # Use the Python of the active environment, so the project's packages are found.
    python -m uvicorn app.main:app --reload --port 8000 --env-file .env
}
finally {
    # Clear the key and lock the vault when the server stops.
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
    bw lock | Out-Null
    Remove-Item Env:BW_SESSION -ErrorAction SilentlyContinue
}
