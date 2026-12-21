# Documentação Técnica (`DOCUMENTACAO.md`) — `RoboGoData_PlanilhaAntiga`

## 1. Arquitetura em 4 Etapas + Painel Desktop

| Etapa | Script | Acesso ao Go.Data | Entrada → Saída |
| :--- | :--- | :--- | :--- |
| **Interface** | `painel_crie.py` | Orquestra subprocessos worker | GUI Tkinter com contadores, config local e logs |
| **Etapa 1** | `triagem_planilha.py` | **Somente leitura** (API REST) | Aba `ORIGINAL` + Drive/OCR → Aba `CODIFICADO` + marcador `STATUS TRIAGEM` |
| **Etapa 2** | `teste_pessoal.py` | **Escrita** (Playwright) | Casos aprovados da `CODIFICADO` → Criação no Go.Data + `STATUS ROBÔ`, `DATA/HORA GO.DATA`, `ID GO.DATA` |
| **Etapa 3** | `conferir_avaliacoes_godata.py` | **Somente leitura** (API REST) | Casos com `ID GO.DATA` → Colunas `X–AC` da `CODIFICADO` + repasse para aba `acompanhamento` |
| **Etapa 4** | `atualizar_planilha_oficial_2026.py` | Nenhum | `CODIFICADO` → Planilha oficial (`Respostas 2026` + `Inseridos no SIALE`) |

## 2. Regras Clínicas e Operacionais da Triagem (`triagem_planilha.py`)
- **Listas oficiais:** utiliza `godata_listas_cache.json` (51 salas de vacina de Florianópolis, 68 categorias de Indicação Clínica e sublistas oficiais de vacinas).
- **Anexos e OCR:** baixa prescrição e caderneta do Drive, extrai texto com `pypdf` e recorre ao OCR nativo offline do Windows (`Windows.Media.Ocr` via PowerShell) para PDFs escaneados e imagens (`Pillow`).
- **Validação de prescrição:**
  - Médico/CRM parcialmente ilegível/cortado passa (`OK`); bloqueia apenas se `AUSENTE`.
  - Enfermeiro (COREN): aceito **exclusivamente** para **Usuário de PrEP (categoria 60)**; bloqueado para TARV (HIV) e demais categorias.
  - Anexos invertidos (caderneta ↔ prescrição) passam e têm os links corrigidos automaticamente na `CODIFICADO`.
  - Categoria `(59)` (crianças 5–11 anos — COVID-19) aceita caderneta + prescrição OU duas cadernetas.
- **Critérios clínicos específicos:**
  - Hepatite A: não exige exame anti-HAV.
  - Pneumo 20 (`VPC20`): bloqueia se `pneumo23_doses >= 2` na caderneta OU se paciente tiver idade `>= 85` anos pedindo apenas `VPC20`.
  - Asma (`CID J45`): exige menção explícita a `moderada` ou `grave`.
  - HIV + MPOX: manter na categoria `(2)` (não usar categoria `(68)` neste momento).
- **Duplicatas:** compara `Nome + Nome da mãe` ou `Nome + Data de nascimento` apenas contra casos ativos (`AGUARDANDO ANÁLISE`, `Aprazado` ou sem classificação), permitindo redigitação livre de `Pendente de informações` e `Negado`.
- **Modo incremental:** nunca limpa linhas já marcadas com `Codificado` em `STATUS TRIAGEM` (coluna T da `ORIGINAL`).

## 3. Variáveis de Ambiente (`env_loader.py` / `.env`)
- `GODATA_USER`, `GODATA_PASS`, `GODATA_BASE_URL`, `GODATA_LOGIN_URL`, `GODATA_API_BASE`, `GODATA_OUTBREAK_ID`
- `SPREADSHEET_TRABALHO_ID`, `SPREADSHEET_OFICIAL_ID`, `GOOGLE_SHEET_NAME`, `GOOGLE_CREDENTIALS_FILE`
- `ABA_ORIGINAL`, `ABA_CODIFICADO`, `ABA_ACOMPANHAMENTO`, `ABA_RESPOSTAS_OFICIAL`, `ABA_INSERIDOS_OFICIAL`, `LINHA_INICIAL_RESPOSTAS`, `NOME_DIGITADOR`
- `GODATA_HEADLESS`, `GODATA_LIMITE_LINHAS`, `GEMINI_API_KEY` (opcional)
