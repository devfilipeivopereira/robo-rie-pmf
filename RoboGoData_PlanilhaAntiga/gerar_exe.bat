@echo off
setlocal
chcp 65001 >nul
echo ============================================================
echo   Gerando executavel atualizado: PainelCRIE_GoData.exe
echo ============================================================

set "ORIG=%~dp0"
if "%ORIG:~-1%"=="\" set "ORIG=%ORIG:~0,-1%"
set "BUILD_DIR=%TEMP%\build_painel_crie"

if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%"
mkdir "%BUILD_DIR%"

copy /Y "%ORIG%\painel_crie.py" "%BUILD_DIR%\" >nul
copy /Y "%ORIG%\triagem_planilha.py" "%BUILD_DIR%\" >nul
copy /Y "%ORIG%\teste_pessoal.py" "%BUILD_DIR%\" >nul
copy /Y "%ORIG%\conferir_avaliacoes_godata.py" "%BUILD_DIR%\" >nul
copy /Y "%ORIG%\atualizar_planilha_oficial_2026.py" "%BUILD_DIR%\" >nul
if exist "%ORIG%\env_loader.py" copy /Y "%ORIG%\env_loader.py" "%BUILD_DIR%\" >nul

pushd "%BUILD_DIR%"
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name PainelCRIE_GoData ^
    --paths "%BUILD_DIR%" ^
    --hidden-import triagem_planilha ^
    --hidden-import teste_pessoal ^
    --hidden-import conferir_avaliacoes_godata ^
    --hidden-import atualizar_planilha_oficial_2026 ^
    --hidden-import env_loader ^
    --hidden-import pypdf ^
    --hidden-import PIL ^
    --hidden-import PIL.Image ^
    --hidden-import PIL.ImageOps ^
    --hidden-import gspread ^
    --hidden-import google.oauth2.service_account ^
    --hidden-import googleapiclient.discovery ^
    --hidden-import googleapiclient.http ^
    --hidden-import gdown ^
    --hidden-import playwright.sync_api ^
    --collect-all playwright ^
    --collect-data googleapiclient ^
    --collect-data certifi ^
    painel_crie.py
set "ERR=%ERRORLEVEL%"
popd

if not "%ERR%"=="0" (
    echo [ERRO] Falha ao gerar o executavel. Verifique se o PyInstaller esta instalado.
    pause
    exit /b %ERR%
)

copy /Y "%BUILD_DIR%\dist\PainelCRIE_GoData.exe" "%ORIG%\PainelCRIE_GoData.exe"
if errorlevel 1 (
    echo [AVISO] Feche o PainelCRIE_GoData.exe aberto antes de substituir o arquivo.
    pause
    exit /b 1
)

echo.
echo [OK] PainelCRIE_GoData.exe atualizado com sucesso!
endlocal
