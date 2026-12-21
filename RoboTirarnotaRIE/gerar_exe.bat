@echo off
chcp 65001 >nul
pushd "%~dp0"
echo ============================================================
echo   RoboTirarnotaRIE - Geracao do Executavel (.exe)
echo ============================================================
if not exist ".venv\Scripts\python.exe" (
    echo Execute 'instalar.bat' antes de gerar o executavel.
    popd
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat

pyinstaller --noconfirm --onedir --windowed ^
  --name "RoboTirarnotaRIE" ^
  --add-data "data\sies_catalogo.json;data" ^
  --collect-all customtkinter ^
  main.py

echo.
echo Executavel gerado em: dist\RoboTirarnotaRIE\RoboTirarnotaRIE.exe
echo Copie as pastas 'credentials' e 'config' para junto do .exe quando distribuir.
popd
pause
