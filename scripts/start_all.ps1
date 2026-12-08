#Requires -Version 5.1
<#
.SYNOPSIS
    Starts the local Bilingual Customer Support Voice Agent stack on Windows:
      1. LiveKit Server + Redis (via Docker Compose)
      2. services/voicegw (local STT/TTS gateway on 127.0.0.1:8000) + /healthz wait
      3. LM Studio check (http://127.0.0.1:1234/v1/models)
      4. FastAPI Backend + Web Test UI (127.0.0.1:8080)
      5. LiveKit Agent Worker (support-agent)
#>
param(
    [switch]$WithSip,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Missing virtual environment at $Py. Create it with: uv venv .venv --python 3.11"
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
    Write-Host "[setup] Copied .env.example -> .env" -ForegroundColor Yellow
}

# Load .env into child process environment
Get-Content (Join-Path $Root ".env") | ForEach-Object {
    if ($_ -match '^\s*([^#=]+?)\s*=\s*(.*)\s*$') {
        [Environment]::SetEnvironmentVariable($matches[1], $matches[2], "Process")
    }
}
if (-not $env:OPENBLAS_NUM_THREADS) { $env:OPENBLAS_NUM_THREADS = "1" }
if (-not $env:OMP_NUM_THREADS) { $env:OMP_NUM_THREADS = "1" }
if (-not $env:MKL_NUM_THREADS) { $env:MKL_NUM_THREADS = "1" }

Write-Host "[1/5] Starting Redis + LiveKit Server..." -ForegroundColor Cyan
if ($WithSip) {
    docker compose --profile sip up -d
} else {
    docker compose up -d
}
if ($LASTEXITCODE -ne 0) {
    throw "docker compose up failed. Make sure Docker Desktop is running."
}

$VoicegwHealth = if ($env:VOICEGW_HEALTH_URL) { $env:VOICEGW_HEALTH_URL } else { "http://127.0.0.1:8000/healthz" }
$VoicegwPort = if ($env:VOICEGW_PORT) { $env:VOICEGW_PORT } else { "8000" }
$BackendPort = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8080" }
$LlmBase = if ($env:LLM_BASE_URL) { $env:LLM_BASE_URL.TrimEnd("/") } else { "http://127.0.0.1:1234/v1" }

Write-Host "[2/5] Checking LLM endpoint ($LlmBase/models)..." -ForegroundColor Cyan
try {
    $null = Invoke-RestMethod -Uri "$LlmBase/models" -TimeoutSec 3
    Write-Host "      LM Studio / LLM API reachable." -ForegroundColor Green
} catch {
    Write-Warning "LLM API at $LlmBase is not reachable yet. Start LM Studio Server on :1234 with model qwen/qwen3-1.7b."
}

$RemoteGateway = $VoicegwHealth -notmatch '^https?://(127\.0\.0\.1|localhost|\[::1\])'
$voicegwProc = $null
if ($RemoteGateway) {
    Write-Host "[3/5] Using remote voicegw ($VoicegwHealth); not starting a local one." -ForegroundColor Cyan
} else {
    Write-Host "[3/5] Starting voicegw on 127.0.0.1:$VoicegwPort..." -ForegroundColor Cyan
    $voicegwProc = Start-Process -FilePath $Py `
        -ArgumentList "-m", "voicegw.cli", "serve", "--host", "127.0.0.1", "--port", $VoicegwPort `
        -WorkingDirectory $Root -PassThru
}

$ready = $false
$degradedMsg = $null
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 2
    if ($voicegwProc -and $voicegwProc.HasExited) {
        Write-Warning "voicegw exited early (code $($voicegwProc.ExitCode)). Check the voicegw terminal output."
        break
    }
    try {
        $res = Invoke-RestMethod -Uri $VoicegwHealth -TimeoutSec 2
        if ($res.status -eq "ok") {
            Write-Host "      voicegw healthy ($($res.profile): $($res.asr_engine.engine_id) + $($res.tts_engine.engine_id))." -ForegroundColor Green
            $ready = $true
            break
        }
    } catch {
        $resp = $_.Exception.Response
        if ($resp -and [int]$resp.StatusCode -eq 503) {
            try {
                $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
                $rawBody = $reader.ReadToEnd()
                $errObj = $rawBody | ConvertFrom-Json
                if ($errObj.status -eq "degraded" -and $errObj.errors) {
                    $parts = @()
                    $errObj.errors.PSObject.Properties | ForEach-Object {
                        $e = $_.Value
                        $parts += "$($_.Name) ($($e.engine)): $($e.reason) | Hint: $($e.hint)"
                    }
                    $degradedMsg = $parts -join "; "
                    break
                }
            } catch {}
        }
    }
}
if ($degradedMsg) {
    Write-Warning "voicegw started in degraded state: $degradedMsg"
} elseif (-not $ready) {
    Write-Warning "voicegw did not report status=ok within 180s. Check the voicegw window for hints (e.g. /healthz)."
}

Write-Host "[4/5] Starting FastAPI Backend & Web Test UI on http://127.0.0.1:$BackendPort..." -ForegroundColor Cyan
$WebDir = Join-Path $Root "web"
$WebDistIndex = Join-Path $WebDir "dist\index.html"
if (-not (Test-Path $WebDistIndex)) {
    if (Get-Command pnpm -ErrorAction SilentlyContinue) {
        if (-not (Test-Path (Join-Path $WebDir "node_modules"))) {
            Write-Host "      Installing VertoUI frontend dependencies..." -ForegroundColor Yellow
            pnpm --dir $WebDir install
            if ($LASTEXITCODE -ne 0) { throw "pnpm install failed in web/." }
        }
        Write-Host "      Building VertoUI frontend bundle..." -ForegroundColor Yellow
        pnpm --dir $WebDir build
        if ($LASTEXITCODE -ne 0) { throw "pnpm build failed in web/." }
    } else {
        Write-Warning "web/dist/index.html missing and pnpm not found; backend will return JSON until built."
    }
}
$backendProc = Start-Process -FilePath $Py `
    -ArgumentList "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", $BackendPort `
    -WorkingDirectory $Root -PassThru

Start-Sleep -Seconds 2

Write-Host "[5/5] Starting LiveKit Agent Worker (support-agent)..." -ForegroundColor Cyan
$agentProc = Start-Process -FilePath $Py `
    -ArgumentList "-m", "agent.main", "start" `
    -WorkingDirectory $Root -PassThru

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:$BackendPort"
}

Write-Host ""
Write-Host "All services launched!" -ForegroundColor Green
Write-Host "  Web Test UI : http://127.0.0.1:$BackendPort"
Write-Host "  voicegw API : $VoicegwHealth"
Write-Host "  LiveKit WS  : ws://127.0.0.1:7880"
Write-Host "  PIDs        : voicegw=$($voicegwProc.Id), backend=$($backendProc.Id), agent=$($agentProc.Id)"
Write-Host ""
Write-Host "Press Enter in this terminal to stop all Python services (Docker stays up until 'docker compose down')." -ForegroundColor Yellow
Read-Host | Out-Null

foreach ($p in @($agentProc, $backendProc, $voicegwProc)) {
    if ($p -and -not $p.HasExited) {
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
}
Write-Host "Stopped local Python services."

