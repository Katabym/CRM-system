# Запуск API (при необходимости перезапускает venv)
param(
    [switch]$Reinstall,
    [switch]$WithBot
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$venv = Join-Path $root ".venv"
$py = Join-Path $venv "Scripts\python.exe"

if ($Reinstall -and (Test-Path $venv)) {
    Remove-Item -Recurse -Force $venv
}

if (-not (Test-Path $py)) {
    Write-Host "Создаю виртуальное окружение..." -ForegroundColor Green
    python -m venv $venv
    & $py -m pip install --upgrade pip
    & $py -m pip install -r (Join-Path $root "backend\requirements.txt")
}

# .env из примера
$envFile = Join-Path $root "backend\.env"
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $root "backend\.env.example") $envFile
    Write-Host "Создан backend\.env из примера. Впишите TELEGRAM_BOT_TOKEN при необходимости." -ForegroundColor Yellow
}

Write-Host "Запускаю API на http://127.0.0.1:8000 ..." -ForegroundColor Green
Set-Location (Join-Path $root "backend")
& $py run.py
