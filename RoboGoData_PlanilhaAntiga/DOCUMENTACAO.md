# Documentação Técnica (`DOCUMENTACAO.md`) — `RoboGoData_PlanilhaAntiga`

## 1. Arquitetura em 4 Etapas + Painel Desktop

| Etapa | Script | Acesso ao Go.Data | Entrada → Saída |
| :--- | :--- | :--- | :--- |
| **Interface** | `painel_crie.py` | Orquestra subprocessos worker | GUI Tkinter com contadores, config local e logs |
| **Etapa 1** | `triagem_planilha.py` | **Somente leitura** (API REST) | Aba `ORIGINAL` + Drive/OCR → Aba `CODIFICADO` + marcador `STATUS TRIAGEM` |
| **Etapa 2** | `teste_pessoal.py` | **Escrita** (Playwright) | Casos aprovados da `CODIFICADO` → Criação no Go.Data + `STATUS ROBÔ`, `DATA/HORA GO.DATA`, `ID GO.DATA` |
| **Etapa 3** | `conferir_avaliacoes_godata.py` | **Somente leitura** (API REST) | Casos **em branco ou `AGUARDANDO ANÁLISE`** com `ID GO.DATA` → Colunas `X–AC` da `CODIFICADO` + repasse dinâmico (`VACINA 1..N`) para aba `acompanhamento` |
| **Etapa 4** | `atualizar_planilha_oficial_2026.py` | Nenhum | `CODIFICADO` → Planilha oficial (`Respostas 2026` + `Inseridos no SIALE`) |

## 2. Regras Clínicas e Operacionais da Triagem (`triagem_planilha.py`)
- **Listas oficiais:** utiliza `godata_listas_cache.json` (51 salas de vacina de Florianópolis, 68 categorias de Indicação Clínica e sublistas oficiais de vacinas).
- **Anexos e OCR:** baixa prescrição e caderneta do Drive, extrai texto com `pypdf` e recorre ao OCR nativo offline do Windows (`Windows.Media.Ocr` via PowerShell) para PDFs escaneados e imagens (`Pillow`).
- **Validação de prescrição:**
  - Médico/CRM parcialmente ilegível/cortado passa (`OK`); bloqueia apenas se `AUSENTE`.
  - Enfermeiro (COREN): aceito **exclusivamente** para **Usuário de PrEP (categoria 60)**; bloqueado para TARV (HIV) e demais categorias.
  - **Vacina solicitada obrigatória na prescrição médica:** toda vacina solicitada deve constar descrita na prescrição; se ausente ou prescrição ilegível ao OCR, bloqueia (`PENDÊNCIA`). Exceções únicas: PrEP (categoria `60`) e COVID 5–11 anos (categoria `59`) com duas cadernetas.
  - **RN prematuro solicitando Hexa acelular:** exige descrição explícita de **idade gestacional (IG) E peso ao nascimento** na prescrição médica, cumprindo **`< 33 semanas` (até 32 semanas e 6 dias)** OU **`< 1500 gramas`** ao nascimento.
  - Anexos invertidos (caderneta ↔ prescrição) passam e têm os links corrigidos automaticamente na `CODIFICADO`.
  - Categoria `(59)` (crianças 5–11 anos — COVID-19) aceita caderneta + prescrição OU duas cadernetas.
- **Critérios clínicos específicos:**
  - Hepatite A: não exige exame anti-HAV.
  - Pneumo 20 (`VPC20`): bloqueia se `pneumo23_doses >= 2` na caderneta OU se paciente tiver idade `>= 85` anos pedindo apenas `VPC20`.
  - Asma (`CID J45`): exige menção explícita a `moderada` ou `grave`.
  - **HIV + MPOX:** manter na categoria `(2)` (não usar categoria `(68)` neste momento).
  - **Vacinas omitidas na codificação (`VACINAS_NAO_CODIFICAR_NORM`):** `Vacina hepatite B recombinante (HB)` e `Vacina sarampo, caxumba e rubéola (tríplice viral)` nunca são listadas na coluna `Imunobiológicos solicitados` da aba `CODIFICADO`.
- **Duplicatas:** compara `Nome + Nome da mãe` ou `Nome + Data de nascimento` apenas contra casos ativos (`AGUARDANDO ANÁLISE`, `Aprazado` ou sem classificação), permitindo redigitação livre de `Pendente de informações` e `Negado`.
- **Modo incremental:** nunca limpa linhas já marcadas com `Codificado` em `STATUS TRIAGEM` (coluna T da `ORIGINAL`).

## 2.1 Regras Operacionais da Conferência (`conferir_avaliacoes_godata.py`)
- **Proteção contra sobrescrita:** consulta e grava na `CODIFICADO` **somente** linhas com `CLASSIFICAÇÃO GO.DATA` vazia ou `AGUARDANDO ANÁLISE`; casos já avaliados/editados manualmente são preservados integralmente.
- **Layout dinâmico da aba `acompanhamento`:** mapeia automaticamente todos os blocos `VACINA 1..N` e a posição real de `Mês de entrada` a partir do cabeçalho da planilha (suportando 6, 7 ou mais campos de vacina).
- **Regra de vacinas `Negada`:** inclui como `Negada` na aba `acompanhamento` **apenas as vacinas listadas na coluna K (`Imunobiológicos solicitados`)** que não foram aprazadas no Go.Data (sem incluir vacinas extras que constem somente na prescrição médica).
- **Reprocessamento pontual:** suporta `--reprocessar-paciente "NOME"` para atualizar explicitamente um único paciente na `CODIFICADO` e nos slots da aba `acompanhamento`.

## 3. Variáveis de Ambiente (`env_loader.py` / `.env`)
- `GODATA_USER`, `GODATA_PASS`, `GODATA_BASE_URL`, `GODATA_LOGIN_URL`, `GODATA_API_BASE`, `GODATA_OUTBREAK_ID`
- `SPREADSHEET_TRABALHO_ID`, `SPREADSHEET_OFICIAL_ID`, `GOOGLE_SHEET_NAME`, `GOOGLE_CREDENTIALS_FILE`
- `ABA_ORIGINAL`, `ABA_CODIFICADO`, `ABA_ACOMPANHAMENTO`, `ABA_RESPOSTAS_OFICIAL`, `ABA_INSERIDOS_OFICIAL`, `LINHA_INICIAL_RESPOSTAS`, `NOME_DIGITADOR`
- `GODATA_HEADLESS`, `GODATA_LIMITE_LINHAS`, `GEMINI_API_KEY` (opcional)

## 4. Documentos Institucionais de Apoio (`Documentos_Instrucao_RIE/`)
- `01_Guia_Completo_Salas_de_Vacina_Formulario_Novo_RIE` e `02_Resumo_de_Mesa_Salas_de_Vacina_RIE` (`.pdf`/`.docx`): orientam salas de vacina sobre o fluxo 2027 com lista fechada, necessidade de reenvio completo em pendências, busca prévia em caderneta/CELK/SIPNI, fluxos diretos no CS (violência sexual, `>= 85` anos só VPC20, NIC 2/3 com receita, PrEP) e as 40 categorias do formulário novo.
- `03_Guia_Completo_Medicos_Prescritores_RIE` e `04_Resumo_de_Mesa_Medicos_Prescritores_RIE` (`.pdf`/`.docx`): orientam prescritores sem códigos de formulário nem termos internos, detalhando critérios do Manual CRIE 6ª ed., NT nº 05/2026 (VPC20), doenças autoimunes com imunossupressão terapêutica e HPV4 em PVHA/PrEP sem limite máximo de idade acima de 45 anos.
- `Paciente_Sem_Historico_Vacinal.pdf` (e `.docx`): declaração padrão anexável no formulário quando o paciente não possui histórico vacinal após esgotar buscas na caderneta física, CELK e SIPNI.
