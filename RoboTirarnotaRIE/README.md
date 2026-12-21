# RoboTirarnotaRIE — Automação Final de Imunobiológicos Especiais (SIES + D2 + E-mail)

Aplicativo desktop Windows com interface gráfica moderna (**CustomTkinter**) desenvolvido para automatizar a etapa final do fluxo de Imunobiológicos Especiais (RIE — SMS Florianópolis): emissão de Nota de Fornecimento (NFM) no **SIES**, soma de doses **D2** do Celk Saúde, envio de e-mail HTML padronizado aos Centros de Saúde e baixa em lote na Planilha Google.

---

## 1. Objetivo e Funcionalidades

1. **Leitura da Planilha Google (`src/sheets_service.py`):**
   - Filtra automaticamente pacientes com `EVOLUÍDO = TRUE`, status preenchido e `Nº da NOTA` vazio, agrupados por **Centro de Saúde (CS)**.
2. **Importação do relatório de `D2` (`src/d2_loader.py`):**
   - Lê arquivos `.xlsx` ou `.csv` exportados do Celk Saúde (doses de continuidade de esquema) e soma automaticamente às doses `Autorizada` da planilha (`src/batch_planner.py`).
3. **Emissão de Nota de Fornecimento (NFM) no SIES (`src/sies_bot.py`):**
   - Automatiza todo o fluxo do SIES via Playwright em navegador visível (Pedido Externo → 1ª Autorização Área Técnica → 2ª Autorização Coordenação → Elaboração da NFM com FEFO automático → Confirmação → Captura do `Nº da NFM`).
   - Abre o boleto limpo (`mostra_nfm.asp` → `boletonfm.asp`), salva em PDF (`notas_pdf/`) e envia para a impressora local.
   - **Fluxo inteligente sem nota (`X`):** quando nenhuma vacina do CS exige nota no SIES (ex.: vacinas já disponíveis no CS, `Negada` ou `Dose aplicada`), pula o SIES, envia o e-mail sem número de nota e marca `X` na planilha.
4. **Envio de E-mail HTML Padronizado (`src/email_service.py`):**
   - Gera e envia e-mails via SMTP (Gmail / Google Workspace com Senha de App) com tabela colorida, destaque para vacinas `Negada` e tabela adicional `D2:` quando houver continuidade de esquema.
5. **Atualização da Planilha em Lote:**
   - Preenche `Nº da NOTA` (ou `X`) e altera `Autorizada` → `Dose enviada`, preservando `Negada` e `Dose aplicada`.
6. **Interface Desktop Completa (`src/app_ui.py`):**
   - Abas dedicadas para operação por lote, pré-visualização de e-mails, cadastro de Unidades/CSs e e-mails, De/Para de Vacinas SIES, histórico de envios e testes de conexão.

---

## 2. Estrutura de Arquivos

| Arquivo / Pasta | Função |
| :--- | :--- |
| `main.py` | Ponto de entrada da aplicação desktop |
| `src/app_ui.py` | Interface gráfica completa (CustomTkinter) |
| `src/batch_planner.py` | Agrupamento por CS e cálculo de doses (Planilha + D2) |
| `src/config_manager.py` | Gerenciamento de `config/settings.json` e catálogo SIES |
| `src/d2_loader.py` | Leitura de relatórios `.xlsx` e `.csv` de doses D2 |
| `src/email_service.py` | Montagem de HTML e envio SMTP |
| `src/history_store.py` | Persistência local do histórico de lotes processados |
| `src/models.py` | Estruturas de dados (`dataclasses`) |
| `src/sheets_service.py` | Integração leitura/escrita com Google Sheets |
| `src/sies_bot.py` | Robô Playwright para o sistema SIES |
| `data/sies_catalogo.json` | Catálogo de 82 unidades solicitantes e insumos oficiais do SIES |
| `docs/sies_fluxo.md` | Documentação técnica detalhada de todas as telas e formulários ASP do SIES |
| `tests/test_core.py` | Testes unitários automatizados das regras de negócio |
| `instalar.bat` / `executar.bat` / `gerar_exe.bat` | Scripts Windows de instalação, execução e build `.exe` |

---

## 3. Tecnologias Utilizadas

- **Linguagem:** Python 3.11+
- **Interface Gráfica:** CustomTkinter (`customtkinter`)
- **Automação Web:** Playwright (`playwright`)
- **Planilhas Google & Excel:** `gspread`, `google-auth`, `openpyxl`
- **E-mail:** `smtplib` (stdlib Python)
- **Testes:** `unittest` (stdlib Python)
- **Empacotamento:** PyInstaller (`pyinstaller`)

---

## 4. Dependências Necessárias

Listadas em [`requirements.txt`](./requirements.txt):
- `customtkinter>=5.2.2`
- `gspread>=6.1.0`
- `google-auth>=2.35.0`
- `openpyxl>=3.1.5`
- `playwright>=1.48.0`
- `pyinstaller>=6.10.0`

---

## 5. Instruções de Instalação e Configuração

### Instalação rápida (Windows)
1. Certifique-se de ter **Python 3.11+** instalado (`Add python.exe to PATH` marcado).
2. Execute **`instalar.bat`** (cria `.venv`, instala as bibliotecas e baixa o Chromium do Playwright).

Ou manualmente via PowerShell:
```powershell
cd RoboTirarnotaRIE
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

### Configuração inicial (na aba **Configurações & Testes** do app)
Todas as credenciais ficam salvas localmente em `config/settings.json` e `credentials/service_account.json` (ambos protegidos pelo `.gitignore`):

1. **Google Sheets (Service Account JSON):**
   - No [Google Cloud Console](https://console.cloud.google.com/), ative **Google Sheets API** e **Google Drive API**.
   - Crie uma Conta de Serviço, baixe a chave JSON e salve em `credentials/service_account.json`.
   - Compartilhe a planilha Google como **Editor** com o `client_email` do JSON.
   - Informe o `ID da Planilha` na aba **Configurações** (ou via variável `SPREADSHEET_ID` no `.env`) e clique em **Testar Planilha Google**.
2. **E-mail (SMTP Gmail / Google Workspace):**
   - Ative a **Verificação em duas etapas** na Conta Google → **Senhas de app** → gere uma senha de 16 dígitos.
   - Informe o remetente, a assinatura e a Senha de App na aba **Configurações** e clique em **Testar Conexão SMTP**.
3. **SIES:**
   - Informe usuário/senha na aba **Configurações** ou deixe em branco para fazer login manual assistido quando o navegador abrir.
4. **Unidades / CSs e Vacinas:**
   - Na aba **Unidades / CSs e E-mails**, preencha os e-mails de cada Centro de Saúde (os códigos oficiais do SIES já vêm pré-carregados de `data/sies_catalogo.json`).
   - Na aba **Vacinas (De/Para)**, ajuste quais vacinas exigem nota no SIES e a apresentação correspondente.

---

## 6. Como Executar em Outro Computador

### Abrir o aplicativo
Execute **`executar.bat`** ou via terminal:
```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

### Rodar os testes automatizados
```powershell
python -m unittest discover -s tests -v
```

### Gerar executável Windows (`.exe`) — Opcional
Execute **`gerar_exe.bat`** (gera `dist\RoboTirarnotaRIE\RoboTirarnotaRIE.exe`).

---

## 7. Estado Atual do Desenvolvimento e Próximos Passos

### Estado Atual
- **Implementação completa e modularizada**, com documentação do fluxo SIES (`docs/sies_fluxo.md`) e suíte de testes unitários passando (`tests/test_core.py`).
- Pronto para configuração local de credenciais, cadastro de e-mails dos CSs e validação assistida em produção.

### Próximos Passos
- Validar o fluxo completo de impressão automática de PDFs nas impressoras da unidade.
- Cadastrar e revisar a lista completa de e-mails dos Centros de Saúde no `config/settings.json` local (não versionado).
- Integrar leitura automática de status com o futuro projeto `RoboEvolucaoCelk`.
