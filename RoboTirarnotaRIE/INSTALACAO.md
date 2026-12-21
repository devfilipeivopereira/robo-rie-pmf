# Guia de Instalação e Configuração (`INSTALACAO.md`) — `RoboTirarnotaRIE`

## 1. Pré-requisitos
- Windows 10 ou Windows 11 com Python 3.11+ (`Add python.exe to PATH`).

## 2. Instalação Rápida (Windows)
Execute **`instalar.bat`** na pasta `RoboTirarnotaRIE/` (cria `.venv`, instala `requirements.txt` e baixa o Chromium do Playwright).

Ou manualmente via PowerShell:
```powershell
cd RoboTirarnotaRIE
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

## 3. Configuração Local (Via App — Aba "Configurações & Testes")
As configurações ficam salvas localmente em `config/settings.json` (nunca versionado no Git):
1. **Google Sheets:** coloque a chave JSON da Conta de Serviço em `credentials/service_account.json`, compartilhe a planilha como **Editor** com o `client_email`, informe o ID da planilha e clique em **Testar Planilha Google**.
2. **SMTP (Gmail / Google Workspace):** gere uma Senha de App de 16 dígitos (Verificação em duas etapas → Senhas de app), informe remetente, assinatura e senha e clique em **Testar Conexão SMTP**.
3. **SIES:** informe usuário/senha ou deixe vazio para login manual assistido no navegador.
4. **Unidades / CSs e Vacinas:** preencha os e-mails dos Centros de Saúde e revise o mapeamento De/Para de vacinas.

## 4. Execução e Build
- **Abrir aplicativo:** `executar.bat` ou `python main.py`
- **Rodar testes:** `python -m unittest discover -s tests -v`
- **Gerar `.exe` (opcional):** `gerar_exe.bat`
