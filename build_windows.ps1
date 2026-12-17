# ============================================================
# build_windows.ps1 - Rigenera eseguibile (.exe) e installer
#
# Da eseguire in PowerShell dalla cartella del progetto:
#   .\build_windows.ps1
#
# Risultati:
#   dist\JarvisTradingBot.exe                 (app portatile)
#   installer-output\JarvisTradingBot-Setup.exe (installer Windows)
# Per l'installer serve Inno Setup 6:  https://jrsoftware.org/isdl.php
# ============================================================

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 1) Ambiente e dipendenze
if (-not (Test-Path ".venv")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -q -r requirements.txt pyinstaller

# 2) Eseguibile singolo con finestra (niente console)
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed `
    --name JarvisTradingBot jarvis_gui.py

# 3) Installer con Inno Setup (se installato)
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { $iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" }
if (Test-Path $iscc) {
    & $iscc installer.iss
    Write-Host "Fatto: installer in installer-output\JarvisTradingBot-Setup.exe"
} else {
    Write-Host "Inno Setup non trovato: exe creato, installer saltato."
    Write-Host "Installa Inno Setup 6 e riesegui questo script per il setup."
}
