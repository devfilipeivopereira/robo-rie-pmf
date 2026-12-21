@echo off
setlocal
chcp 65001 >nul
echo ============================================================
echo   Instalador de Atalho — Painel CRIE - Go.Data
echo ============================================================
echo.

set "PASTA=%~dp0"
if "%PASTA:~-1%"=="\" set "PASTA=%PASTA:~0,-1%"
set "ALVO=%PASTA%\PainelCRIE_GoData.exe"

if not exist "%ALVO%" (
    echo [ERRO] Nao foi possivel encontrar "PainelCRIE_GoData.exe" na pasta:
    echo   %PASTA%
    echo.
    echo Verifique se o arquivo PainelCRIE_GoData.exe esta na mesma pasta deste instalador.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ws = New-Object -ComObject WScript.Shell; " ^
    "$desk = [Environment]::GetFolderPath('Desktop'); " ^
    "$lnkPath = Join-Path $desk 'Painel CRIE - Go.Data.lnk'; " ^
    "$sc = $ws.CreateShortcut($lnkPath); " ^
    "$sc.TargetPath = '%ALVO%'; " ^
    "$sc.WorkingDirectory = '%PASTA%'; " ^
    "$sc.Description = 'Painel CRIE - Triagem, Go.Data, Avaliacoes e Planilha Oficial'; " ^
    "$sc.IconLocation = '%ALVO%,0'; " ^
    "$sc.Save(); " ^
    "Write-Host '[OK] Atalho criado em:' $lnkPath"

if errorlevel 1 (
    echo.
    echo [ERRO] Nao foi possivel criar o atalho na Area de Trabalho.
    pause
    exit /b 1
)

echo.
echo Pronto! O atalho "Painel CRIE - Go.Data" ja esta na sua Area de Trabalho.
echo Sempre que o robo for atualizado no servidor, o seu atalho abrira a versao nova automaticamente!
echo.
if /i not "%~1"=="--silencioso" pause
endlocal
