@echo off
setlocal
cd /d "%~dp0"
where docker >nul 2>nul || goto :missing
if not exist ".env" if not defined WD_DB_PASSWORD (
    powershell.exe -NoProfile -Command "$bytes=New-Object byte[] 24; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); $rng.GetBytes($bytes); $rng.Dispose(); 'WD_DB_PASSWORD='+[BitConverter]::ToString($bytes).Replace('-','') | Set-Content -Encoding Ascii .env"
    if errorlevel 1 goto :failure
)
echo Erststart mit Download der Modelle kann mehrere Minuten dauern.
docker compose up --wait --wait-timeout 480 --build
if errorlevel 1 goto :failure
start "" "http://127.0.0.1:8040"
echo Beenden mit docker compose stop
pause
exit /b 0
:missing
echo Docker Desktop mit Linux-Containern installieren und starten.
pause
exit /b 1
:failure
echo Start fehlgeschlagen. Docker Desktop, Internetzugang und Port 8040 pruefen.
pause
exit /b 1
