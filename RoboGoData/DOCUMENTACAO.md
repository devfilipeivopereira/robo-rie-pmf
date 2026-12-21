# Documentação Técnica (`DOCUMENTACAO.md`) — `RoboGoData`

## 1. Objetivo Técnico
Automação da digitação em lote de requisições de imunobiológicos especiais no sistema **Go.Data** a partir da planilha Google **`RIE 2027`**, utilizando **Python + Playwright + Google Sheets/Drive API**.

## 2. Fluxo de Execução (`teste_pessoal.py`)
1. Carrega variáveis de ambiente do `.env` via `env_loader.carregar_env()`.
2. Autentica nas APIs Google Sheets e Google Drive (`drive.readonly`) usando `credenciais.json`.
3. Lê as linhas da planilha configurada em `GOOGLE_SHEET_NAME` (padrão: `RIE 2027`) e filtra apenas linhas com `STATUS ROBÔ` vazio ou contendo `Não inserido`.
4. Baixa anexos (prescrição médica e caderneta) para `anexos_temp/` com cache por ID do Drive (`anexos_temp/cache_anexos.json`).
5. Abre o Go.Data via Playwright, faz login automático (e re-login se a sessão expirar) e preenche:
   - Aba `Pessoal` (nome, mãe, sexo, endereço, bairro, local `florianópolis`);
   - Aba `Epidemiologia` (`AGUARDANDO ANÁLISE`, data atual, situação `não se aplica`);
   - Aba `Questionário` (CPF `00000000000`, Regional, Município, Unidade de Saúde, uploads, Indicação clínica e Vacinas);
   - Aba `Feito` (`Criar caso`) e gravação de `Inserido no Go.Data - ...` somente após confirmação real do salvamento.

## 3. Variáveis de Ambiente (`.env`)
- `GODATA_USER` e `GODATA_PASS`
- `GODATA_LOGIN_URL`
- `GOOGLE_SHEET_NAME` (padrão: `RIE 2027`)
- `GOOGLE_CREDENTIALS_FILE` (padrão: `credenciais.json`)
