@echo off
chcp 65001 >nul
pushd "%~dp0"
echo ============================================================
echo   RoboTirarnotaRIE - Instalacao de Dependencias (Windows)
echo ============================================================
echo.

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py"
if not defined PYCMD (
    where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
    echo [ERRO] Python nao encontrado. Instale Python 3.11+ em https://www.python.org/downloads/
    popd
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Criando ambiente virtual .venv...
    %PYCMD% -m venv .venv
)

call .venv\Scripts\activate.bat
echo Atualizando pip e instalando pacotes...
python -m pip install --upgrade pip
pip install -r requirements.txt

echo.
echo Instalando navegador Chromium do Playwright...
python -m playwright install chromium

echo.
echo ============================================================
echo   Instalacao concluida! Execute 'executar.bat' para abrir.
echo ============================================================
popd
pause
