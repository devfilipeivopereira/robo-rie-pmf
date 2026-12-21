# Guia de Instalação e Configuração (`INSTALACAO.md`) — `RoboEvolucaoCelk`

> **Nota:** este projeto ainda está em fase de planejamento (sem código-fonte executável).

## Preparação Prevista para Início do Desenvolvimento
1. Criar ambiente virtual Python 3.11+ (`python -m venv .venv`).
2. Criar `requirements.txt` com `playwright`, `gspread` e `google-auth`.
3. Copiar `.env.example` para `.env` e preencher localmente `CELK_URL`, `CELK_USER`, `CELK_PASS` e `SPREADSHEET_ID` (nunca enviar `.env` ao GitHub).
4. Adicionar localmente a chave JSON da Conta de Serviço Google (`credenciais.json`).
