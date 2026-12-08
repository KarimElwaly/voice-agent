param(
    [Parameter(Mandatory = $true)][string]$HfToken,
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

if (-not (Test-Path .venv)) { py -3.11 -m venv .venv }
& .\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -e ".[gpu,voxcpm]" --extra-index-url https://download.pytorch.org/whl/cu124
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
