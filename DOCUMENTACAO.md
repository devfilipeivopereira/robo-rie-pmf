# Documentação Técnica Consolidada (`DOCUMENTACAO.md`) — `robo-rie-pmf`

Este documento apresenta a arquitetura técnica, os módulos, os contratos de dados e as integrações de todos os projetos do ecossistema de automação **RIE / CRIE — SMS Florianópolis**.

Para detalhes específicos de cada sistema, consulte também o `DOCUMENTACAO.md` dentro de cada pasta de projeto.

---

## 1. Arquitetura Geral do Ecossistema

O ecossistema automatiza o ciclo de vida completo das solicitações de imunobiológicos especiais em **4 projetos especializados**:

1. **`RoboGoData_PlanilhaAntiga/`** — Fluxo completo da planilha RIE 2026:
   - Leitura incremental da aba `ORIGINAL` + triagem clínica + OCR offline de anexos → aba `CODIFICADO`.
   - Digitação automatizada no Go.Data (apenas casos aprovados) com gravação de `ID GO.DATA`.
   - Consulta somente leitura das avaliações na API do Go.Data **apenas para casos em branco ou `AGUARDANDO ANÁLISE`** → atualização da `CODIFICADO` + alimentação dinâmica (`VACINA 1..N`) da aba `acompanhamento` (marcando como `Negada` apenas vacinas da coluna K `Imunobiológicos solicitados`).
   - Sincronização com a planilha oficial 2026 (`Respostas 2026` + `Inseridos no SIALE`).
   - Interface gráfica desktop em Tkinter (`painel_crie.py`).
2. **`RoboGoData/`** — Robô de digitação no Go.Data adaptado ao novo layout da planilha **`RIE 2027`**.
3. **`RoboEvolucaoCelk/`** — *(Em planejamento)* Automação de registro das evoluções/liberações no prontuário eletrônico Celk Saúde, marcando `EVOLUÍDO = TRUE` na aba `acompanhamento`.
4. **`RoboTirarnotaRIE/`** — Aplicativo desktop modular (CustomTkinter + Playwright) para a etapa final:
   - Agrupamento por Centro de Saúde de casos `EVOLUÍDO = TRUE` sem `Nº da NOTA`.
   - Soma de doses `D2` exportadas do Celk Saúde (`.xlsx` / `.csv`).
   - Emissão automatizada de Nota de Fornecimento (NFM) no SIES com impressão/salvamento do boleto limpo em PDF (`mostra_nfm.asp` → `boletonfm.asp`).
   - Envio de e-mail HTML padronizado aos Centros de Saúde via SMTP.
   - Baixa em lote na Planilha Google (`Autorizada` → `Dose enviada` + número da nota ou `X`).

---

## 2. Integrações Externas e Protocolos

| Sistema | Biblioteca / Mecanismo | Autenticação | Operações |
| :--- | :--- | :--- | :--- |
| **Google Sheets** | `gspread` + `google-auth` | Service Account JSON (`credenciais.json` / `credentials/service_account.json`) | Leitura e escrita em lote |
| **Google Drive** | `google-api-python-client` (`drive.readonly`) / `gdown` | Service Account JSON | Download de prescrições e cadernetas |
| **Go.Data API REST** | `urllib.request` (`/api/users/login`, `/api/outbreaks/...`) | Token de sessão (`GODATA_USER` / `GODATA_PASS` via `.env`) | Somente leitura (listas e avaliações) |
| **Go.Data Web UI** | `playwright` (Chromium / Edge / Chrome) | Login web (`GODATA_USER` / `GODATA_PASS`) | Criação de casos aprovados |
| **SIES (`sies.saude.gov.br`)** | `playwright` (navegador visível) | Login local (`config/settings.json`) ou manual assistido | Pedido externo, 2 autorizações, NFM e boleto PDF |
| **SMTP (Gmail / Workspace)** | `smtplib` (STARTTLS porta 587) | Senha de App (`config/settings.json`) | Envio de e-mails HTML aos CSs |
| **OCR Offline** | PowerShell + Windows Runtime OCR (`Windows.Media.Ocr`) + `pypdf` + `Pillow` | Nenhuma (100% local) | Extração de texto de prescrições e cadernetas |

---

## 3. Segurança, Configuração e Isolamento de Dados

- **Carregamento de `.env` sem dependências externas:** os projetos `RoboGoData_PlanilhaAntiga` e `RoboGoData` utilizam `env_loader.py` (apenas biblioteca padrão do Python) para carregar variáveis locais de `.env` sem sobrescrever variáveis já presentes no ambiente.
- **Configuração local do `RoboTirarnotaRIE`:** gerenciada em `config/settings.json` via `src/config_manager.py`, com valores padrão opcionais vindos de variáveis de ambiente (`SPREADSHEET_ID`, `SMTP_SENDER_EMAIL`).
- **Proteção no controle de versão:** `.gitignore` na raiz e em cada subprojeto bloqueia qualquer arquivo de credencial, `.env`, log, anexo de paciente, print de tela, auditoria JSON, PDF de nota ou executável `.exe`.

---

## 4. Artefatos Técnicos Compartilhados

- [`docs/ARQUITETURA_E_CONTINUIDADE.md`](./docs/ARQUITETURA_E_CONTINUIDADE.md) — visão arquitetural e roadmap técnico.
- [`docs/tabela_de_mapeamento.xlsx`](./docs/tabela_de_mapeamento.xlsx) — mapeamento oficial campo a campo do formulário Go.Data.
- [`RoboGoData_PlanilhaAntiga/godata_listas_cache.json`](./RoboGoData_PlanilhaAntiga/godata_listas_cache.json) — listas públicas de salas de vacina, 68 indicações clínicas e vacinas do Go.Data.
- [`RoboTirarnotaRIE/data/sies_catalogo.json`](./RoboTirarnotaRIE/data/sies_catalogo.json) — catálogo de 82 unidades solicitantes e insumos do SIES.
- [`RoboTirarnotaRIE/docs/sies_fluxo.md`](./RoboTirarnotaRIE/docs/sies_fluxo.md) — especificação completa das URLs, campos e seletores ASP do SIES.
