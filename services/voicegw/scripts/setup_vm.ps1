param(
    [string]$HfToken,
    [string]$AsrEngine = "cohere-asr",
    [string]$TtsEngine = "voxcpm2",
    [string]$Voice = "female_msa",
    [int]$Port = 8000,
    [switch]$SetupOnly
)

# One-shot setup + start of the voicegw gateway on a Windows GPU VM (no Docker).
# Run from services\voicegw in an elevated PowerShell (admin is needed for the firewall rules).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

if (-not $HfToken) {
    # Fall back to the repo-root .env (git-ignored), then the HF_TOKEN env var.
    $envFile = Join-Path $PSScriptRoot "..\..\..\.env"
    if (Test-Path $envFile) {
        $line = Get-Content $envFile | Where-Object { $_ -match '^\s*HF_TOKEN\s*=' } | Select-Object -First 1
        if ($line) { $HfToken = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'") }
    }
    if (-not $HfToken) { $HfToken = $env:HF_TOKEN }
    if (-not $HfToken) { throw "No token: pass -HfToken, or put HF_TOKEN=... in the repo-root .env" }
}

function Get-Py311 {
    $p = & py -3.11 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $p) { return $p }
    $candidate = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
    if (Test-Path $candidate) { return $candidate }
    return $null
}

$py = Get-Py311
if (-not $py) {
    Write-Host "Python 3.11 not found; installing via winget..."
    winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
    $py = Get-Py311
    if (-not $py) { throw "Python 3.11 install failed. Install it manually from python.org and re-run." }
}

if (-not (Test-Path .venv)) { & $py -m venv .venv }
if (-not (Test-Path .\.venv\Scripts\Activate.ps1)) { throw "venv creation failed" }
& .\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
# Remove the CPU ONNX Runtime package before installing its GPU build.
pip uninstall -y onnxruntime
pip install -e ".[gpu,voxcpm,supertonic]" --extra-index-url https://download.pytorch.org/whl/cu124
# Needed for Cohere Transcribe 2 / Nano; also provides CohereAsr for the Arabic model.
pip install "transformers[torch,audio] @ git+https://github.com/huggingface/transformers"

foreach ($rule in @(@("voicegw", $Port), @("lmstudio", 1234))) {
    if (-not (Get-NetFirewallRule -DisplayName $rule[0] -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $rule[0] -Direction Inbound -Protocol TCP `
            -LocalPort $rule[1] -Action Allow | Out-Null
    }
}

[Environment]::SetEnvironmentVariable("HF_TOKEN", $HfToken, "User")
$env:HF_TOKEN = $HfToken
$env:VOICEGW_PROFILE = "gpu"
$env:VOICEGW_ASR_ENGINE = $AsrEngine
$env:VOICEGW_TTS_ENGINE = $TtsEngine
$env:VOICEGW_TTS_VOICE = $Voice

nvidia-smi
if ($SetupOnly) { return }
voicegw serve --host 0.0.0.0 --port $Port
