# RoboGoData_PlanilhaAntiga — Suite de Triagem, Codificação e Automação CRIE (RIE 2026)

Suite completa em Python com interface gráfica desktop (**Painel CRIE**) para automatizar as 4 etapas principais do fluxo de **Requisição de Imunobiológicos Especiais (RIE 2026)** entre o Google Sheets, Google Drive e o sistema **Go.Data**.

---

## 1. Objetivo e Funcionalidades

O projeto resolve o processamento diário de requisições de vacinas especiais em **4 etapas integradas**:

1. **Etapa 1 — Triagem, Conferência de Anexos e Codificação (`triagem_planilha.py`):**
   - Operação estritamente **somente leitura** na API do Go.Data (nunca cria nem altera casos no Go.Data).
   - Lê novas linhas da aba `ORIGINAL` (modo incremental controlado pela coluna `STATUS TRIAGEM`).
   - Baixa prescrições médicas e cadernetas de vacina do Google Drive e extrai o texto via `pypdf` (PDFs digitais) e **OCR nativo offline do Windows** (imagens/PDFs escaneados).
   - Codifica `CS responsável pela solicitação`, `Indicação clínica` e `Imunobiológicos solicitados` usando os textos oficiais do Go.Data (`godata_listas_cache.json`).
   - Aplica regras clínicas oficiais do CRIE/PMF:
     - Conferência de nome do paciente e indicação/CID nos anexos;
     - Reorganização automática de links quando caderneta e prescrição são anexadas invertidas;
     - Validação de CRM (aceita parcialmente legível; bloqueia se ausente) e COREN (permitido exclusivamente para PrEP — categoria 60);
     - **Vacina solicitada obrigatória na prescrição médica:** exige que toda vacina solicitada conste descrita na prescrição (ou bloqueia se ausente/ilegível ao OCR; exceções únicas: PrEP cat. 60 e COVID 5–11 anos cat. 59 com duas cadernetas);
     - **RN prematuro solicitando Hexa acelular:** exige descrição de **idade gestacional (IG) E peso ao nascimento** na prescrição médica, atendendo a **`< 33 semanas` (até 32 semanas e 6 dias)** OU **`< 1500 gramas`** ao nascimento;
     - **Vacinas omitidas na codificação:** não lista `Vacina hepatite B recombinante (HB)` nem `Vacina sarampo, caxumba e rubéola (tríplice viral)` na coluna `Imunobiológicos solicitados` ao codificar;
     - Regra da Pneumo 20 (`VPC20`): bloqueia se constarem `>= 2` doses de Pneumo 23 (`VPP23`) ou paciente com idade `>= 85` anos solicitando apenas `VPC20`;
     - Regra de Asma (`CID J45`): exige descrição explícita de `moderada` ou `grave`;
     - Exceção da categoria `(59)` (crianças 5–11 anos — COVID-19): aceita duas cadernetas ou caderneta + prescrição;
     - Detecção inteligente de possíveis duplicatas apenas contra pedidos ativos no Go.Data (liberando redigitação de casos `Pendente de informações` ou `Negado`).
   - Anexa os resultados ao final da aba `CODIFICADO` sem sobrescrever revisões manuais (`SEGUNDA TRIAGEM`).

2. **Etapa 2 — Digitação de Casos Aprovados no Go.Data (`teste_pessoal.py`):**
   - Processa apenas casos aprovados (`OK` na 1ª triagem ou `ok`/`ok código N` na `SEGUNDA TRIAGEM`).
   - Preenche automaticamente as 4 abas do Go.Data via Playwright, faz upload dos anexos, trata confirmação de `Possible duplicates`, realiza auditoria pré-salvamento e grava `STATUS ROBÔ`, `DATA/HORA GO.DATA` e `ID GO.DATA` na aba `CODIFICADO`.

3. **Etapa 3 — Conferência de Avaliações no Go.Data (`conferir_avaliacoes_godata.py`):**
   - Consulta em modo **somente leitura** a API do Go.Data **exclusivamente para casos com `CLASSIFICAÇÃO GO.DATA` vazia ou `AGUARDANDO ANÁLISE`** (nunca reconsulta nem sobrescreve casos já avaliados ou alterados manualmente).
   - Atualiza na aba `CODIFICADO` as colunas `X–AC` (Classificação, Responsável, Data, Observações, Imunobiológicos Aprazados e Conferência de Vacinas).
   - Repassa automaticamente casos `Aprazado` e `Negado` para a aba `acompanhamento` com leitura dinâmica de todos os blocos `VACINA 1..N` (suportando 6, 7 ou mais campos e preservando `Mês de entrada`), incluindo como `Negada` **apenas vacinas listadas na coluna K (`Imunobiológicos solicitados`)** que não foram aprazadas (sem puxar vacinas extras que constem apenas na prescrição médica), além de destacar visualmente `Pneumo 20` em menores de 5 anos.
   - Suporta reprocessamento pontual via `--reprocessar-paciente "NOME"`.

4. **Etapa 4 — Atualização da Planilha Oficial 2026 (`atualizar_planilha_oficial_2026.py`):**
   - Sincroniza os resultados da aba `CODIFICADO` com as abas `Respostas 2026` e `Inseridos no SIALE` da planilha oficial, preservando marcações manuais feitas pela equipe.

5. **Painel Gráfico Desktop (`painel_crie.py`):**
   - Interface amigável em Tkinter unificando as 4 etapas, com contadores ao vivo, botão de configurações (`⚙ Config`), log colorido em tempo real, botão seguro de parada e empacotamento opcional em `.exe` via PyInstaller.

---

## 2. Estrutura de Arquivos

| Arquivo / Pasta | Função |
| :--- | :--- |
| `painel_crie.py` | Interface gráfica principal (Painel CRIE em 4 etapas) |
| `triagem_planilha.py` | Etapa 1: Triagem clínica, leitura/OCR de anexos e codificação incremental |
| `teste_pessoal.py` | Etapa 2: Automação de digitação no Go.Data (Playwright) |
| `conferir_avaliacoes_godata.py` | Etapa 3: Conferência de avaliações via API Go.Data e repasse para `acompanhamento` |
| `atualizar_planilha_oficial_2026.py` | Etapa 4: Atualização da planilha oficial RIE 2026 |
| `env_loader.py` | Carregador leve de variáveis de ambiente a partir do `.env` local |
| `godata_listas_cache.json` | Cache de referência das 51 salas de vacina, 68 indicações e vacinas do Go.Data (sem dados de pacientes) |
| `Documentos_Instrucao_RIE/` | Guias completos (`01`, `03`), resumos de mesa (`02`, `04`), anexo `Paciente_Sem_Historico_Vacinal` (`.pdf`/`.docx`) e notas técnicas oficiais |
| `atualizar_robo.py`, `inspecionar_godata.py`, `ler_planilha.py`, `salvar.py`, `teste_godata.py`, `teste_robo.py` | Scripts auxiliares de diagnóstico e testes manuais de desenvolvimento |
| `requirements.txt` | Dependências Python do projeto |
| `.env.example` | Modelo de variáveis de ambiente (copiar para `.env` e preencher localmente) |

---

## 3. Tecnologias Utilizadas

- **Linguagem:** Python 3.11+
- **Automação Web:** Playwright (Chromium / Edge / Chrome)
- **Integração Google:** `gspread`, `google-auth`, `google-api-python-client`, `gdown`
- **Leitura de PDFs e Imagens:** `pypdf`, `Pillow` + OCR nativo offline do Windows (PowerShell / Windows Runtime)
- **Interface Gráfica:** `tkinter` (biblioteca padrão do Python)
- **Empacotamento opcional:** PyInstaller

---

## 4. Dependências Necessárias

Todas as bibliotecas Python estão listadas em [`requirements.txt`](./requirements.txt):
- `gspread`
- `google-auth`
- `google-api-python-client`
- `playwright`
- `Pillow`
- `pypdf`
- `gdown`
- `pyinstaller` *(opcional, apenas para gerar o `.exe`)*

---

## 5. Instruções de Instalação e Configuração

### Passo 1: Instalar Python e criar ambiente virtual
```powershell
cd RoboGoData_PlanilhaAntiga
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

### Passo 2: Configurar o arquivo `.env`
1. Copie `.env.example` para `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Abra o `.env` e preencha:
   - `GODATA_USER` e `GODATA_PASS` (suas credenciais do Go.Data);
   - `GODATA_OUTBREAK_ID` (ID do surto/agravo no Go.Data);
   - `SPREADSHEET_TRABALHO_ID` (ID da planilha `RIE 2026 PARA DIGITAR`);
   - `SPREADSHEET_OFICIAL_ID` (ID da planilha oficial `RIE - 2026`).

### Passo 3: Configurar a Conta de Serviço do Google (`credenciais.json`)
1. No [Google Cloud Console](https://console.cloud.google.com/), habilite **Google Sheets API** e **Google Drive API**.
2. Crie uma Conta de Serviço, gere uma chave em formato JSON e salve nesta pasta como `credenciais.json`.
3. Compartilhe as planilhas do Google com o e-mail `client_email` do JSON (permissão **Editor**).

---

## 6. Como Executar em Outro Computador

Após concluir a instalação e colocar seus arquivos locais `.env` e `credenciais.json`:

### Opção A — Interface Gráfica (Recomendado para a equipe)
```powershell
python painel_crie.py
```

### Opção B — Linha de Comando (Etapa por Etapa)
```powershell
# 1. Simular triagem sem gravar na planilha (recomendado para testar)
python triagem_planilha.py --dry-run

# 2. Executar triagem incremental (ORIGINAL -> CODIFICADO)
python triagem_planilha.py

# 3. Atualizar cache de listas oficiais do Go.Data (quando houver novas vacinas/indicações)
python triagem_planilha.py --atualizar-godata

# 4. Digitar casos aprovados no Go.Data
python teste_pessoal.py

# 5. Conferir avaliações no Go.Data e alimentar aba acompanhamento
python conferir_avaliacoes_godata.py

# 6. Atualizar Planilha Oficial 2026
python atualizar_planilha_oficial_2026.py
```

### Gerar Executável Windows (`.exe`) — Opcional
```powershell
pyinstaller --noconfirm --onefile --windowed --name PainelCRIE_GoData painel_crie.py
```

---

## 7. Estado Atual do Desenvolvimento e Próximos Passos

### Estado Atual
- **Em produção / operacional** nas 4 etapas via `painel_crie.py` e via CLI.
- Regras clínicas de triagem (PrEP/COREN, CRM, Pneumo 20 × Pneumo 23, idade `>= 85`, Asma CID J45, categoria 59, anexos invertidos e detecção de duplicatas ativas) implementadas e validadas em operação.
- Integração com OCR offline do Windows e modo incremental ativos.

### Próximos Passos
- Criar suíte de testes unitários automatizados para todas as regras clínicas de `triagem_planilha.py`.
- Unificar gradualmente as melhorias deste projeto com o layout da planilha nova (`RoboGoData` / `RIE 2027`).
- Separar configurações de colunas em um arquivo de esquema para facilitar mudanças anuais de formulário.
