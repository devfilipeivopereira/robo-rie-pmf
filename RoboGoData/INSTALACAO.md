# Guia de Instalação e Configuração (`INSTALACAO.md`) — `RoboGoData`

## 1. Pré-requisitos
- Windows 10/11 (ou Linux/macOS com Playwright compatível) e Python 3.11+.

## 2. Instalação
```powershell
cd RoboGoData
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

## 3. Configuração Local
1. Copie `.env.example` para `.env` e preencha `GODATA_USER`, `GODATA_PASS` e `GOOGLE_SHEET_NAME`.
2. Salve a chave JSON da Conta de Serviço Google como `credenciais.json` nesta pasta e compartilhe a planilha `RIE 2027` como **Editor** com o `client_email` do JSON.

## 4. Execução
```powershell
# Opcional: testar leitura da planilha
python ler_planilha.py

# Executar automação de digitação
python teste_pessoal.py
```
