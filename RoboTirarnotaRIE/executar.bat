@echo off
chcp 65001 >nul
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual .venv nao encontrado. Execute 'instalar.bat' primeiro.
    popd
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
python main.py
popd
