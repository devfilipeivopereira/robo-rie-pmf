# RoboGoData — Automação de Digitação no Go.Data (Planilha Nova — RIE 2027)

Robô em Python + Playwright desenvolvido para automatizar o lançamento de solicitações de imunobiológicos especiais no sistema **Go.Data**, lendo os dados da nova estrutura de planilha (**`RIE 2027`**) no Google Sheets e baixando/reaproveitando os anexos (prescrição médica e caderneta de vacina) do Google Drive.

---

## 1. Objetivo e Funcionalidades

- **Leitura inteligente da planilha Google (`RIE 2027`):** processa apenas as linhas cujo `STATUS ROBÔ` esteja em branco ou contendo `Não inserido`, pulando automaticamente os registros já marcados como `Inserido no Go.Data`.
- **Download e cache de anexos do Google Drive:** baixa a prescrição médica e a caderneta de vacina por ID do Drive, reaproveitando arquivos já baixados em execuções anteriores.
- **Preenchimento completo das 4 abas do Go.Data (`teste_pessoal.py`):**
  - Aba 1 (`Pessoal`): dados cadastrais do paciente, endereço e localização padrão (`florianópolis`);
  - Aba 2 (`Epidemiologia`): classificação `AGUARDANDO ANÁLISE`, data de notificação e situação padrão;
  - Aba 3 (`Questionário`): CPF padrão (`00000000000`), Regional, Município, Unidade de Saúde (com rolagem automática em listas longas), upload dos anexos, Indicação Clínica e Imunobiológicos solicitados;
  - Aba 4 (`Feito`): clique em `Criar caso` e gravação de `Inserido no Go.Data - ...` na planilha somente após confirmação real do salvamento.
- **Re-login automático:** se a sessão do Go.Data expirar durante um lote longo, o robô refaz o login automaticamente e retoma da próxima linha.
- **Registro detalhado de logs:** gera `ultimo_log.txt` e histórico em `logs/` (ignorados pelo Git para proteger dados de pacientes).

---

## 2. Estrutura de Arquivos

| Arquivo | Função |
| :--- | :--- |
| `teste_pessoal.py` | Script principal de automação de digitação em lote no Go.Data |
| `env_loader.py` | Carregador leve de variáveis de ambiente a partir do `.env` local |
| `inspecionar_godata.py` | Utilitário para inspecionar seletores e telas do Go.Data no navegador |
| `ler_planilha.py` | Script simples para testar a leitura e colunas da planilha Google |
| `teste_godata.py` | Protótipo inicial de teste de abertura e preenchimento no Go.Data |
| `teste_robo.py` | Teste mínimo de funcionamento do Playwright |
| `atualizar_robo.py` / `salvar.py` | Utilitários auxiliares usados durante a evolução do script |
| `requirements.txt` | Dependências Python necessárias |
| `.env.example` | Modelo de variáveis de ambiente |

---

## 3. Tecnologias Utilizadas

- **Linguagem:** Python 3.11+
- **Automação Web:** Playwright (Chromium)
- **Integração Google:** `gspread`, `google-auth`, `google-api-python-client`, `gdown`

---

## 4. Dependências Necessárias

Listadas em [`requirements.txt`](./requirements.txt):
- `gspread`
- `google-auth`
- `google-api-python-client`
- `playwright`
- `gdown`

---

## 5. Instruções de Instalação e Configuração

### Passo 1: Criar ambiente virtual e instalar dependências
```powershell
cd RoboGoData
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
2. Preencha `GODATA_USER`, `GODATA_PASS` e `GOOGLE_SHEET_NAME` (padrão: `RIE 2027`).

### Passo 3: Adicionar `credenciais.json`
1. Coloque o arquivo JSON da **Conta de Serviço do Google Cloud** (com APIs Sheets e Drive habilitadas) nesta pasta com o nome `credenciais.json`.
2. Compartilhe a planilha `RIE 2027` como **Editor** com o `client_email` do JSON.

---

## 6. Como Executar em Outro Computador

```powershell
# 1. Ative o ambiente virtual
.\.venv\Scripts\Activate.ps1

# 2. (Opcional) Teste primeiro a conexão com a planilha
python ler_planilha.py

# 3. Execute o robô principal
python teste_pessoal.py
```

---

## 7. Estado Atual do Desenvolvimento e Próximos Passos

### Estado Atual
- **Funcional e validado** em lote de testes (`TESTE 1` a `TESTE 9`), pronto para operar na estrutura de planilha `RIE 2027`.

### Próximos Passos
- Portar as melhorias mais recentes de `RoboGoData_PlanilhaAntiga` (captura automática do `ID GO.DATA`, auditoria pós-preenchimento, conferência de avaliações via API e painel gráfico) quando o formulário `RIE 2027` entrar em produção oficial.
- Adicionar modo `--dry-run` e parâmetros por linha de comando (`argparse`).
