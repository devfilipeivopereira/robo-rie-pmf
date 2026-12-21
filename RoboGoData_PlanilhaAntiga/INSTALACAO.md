# Guia de Instalação e Configuração (`INSTALACAO.md`) — `RoboGoData_PlanilhaAntiga`

## 1. Pré-requisitos
- Windows 10 ou Windows 11 (64 bits) — necessário para OCR nativo offline do Windows.
- Python 3.11+ com `python.exe` no PATH.
- Acesso à internet para Google Sheets, Google Drive e Go.Data.

## 2. Instalação das Dependências
```powershell
cd RoboGoData_PlanilhaAntiga
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

## 3. Configuração Local (Segurança)
1. **Criar `.env`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Preencha no `.env`: `GODATA_USER`, `GODATA_PASS`, `GODATA_OUTBREAK_ID`, `SPREADSHEET_TRABALHO_ID` e `SPREADSHEET_OFICIAL_ID`.
2. **Adicionar `credenciais.json`:**
   - Crie uma Conta de Serviço no Google Cloud com **Google Sheets API** e **Google Drive API** ativas.
   - Salve a chave JSON como `credenciais.json` nesta pasta.
   - Compartilhe as planilhas Google como **Editor** com o `client_email` do JSON.

## 4. Execução
- **Painel gráfico (recomendado):** `python painel_crie.py`
- **Triagem simulada (sem gravar):** `python triagem_planilha.py --dry-run`
- **Triagem real:** `python triagem_planilha.py`
- **Digitação no Go.Data:** `python teste_pessoal.py`
- **Conferência de avaliações (somente `AGUARDANDO ANÁLISE` / em branco):** `python conferir_avaliacoes_godata.py`
- **Conferência em modo simulação:** `python conferir_avaliacoes_godata.py --dry-run`
- **Reprocessar aprazamento de um paciente específico:** `python conferir_avaliacoes_godata.py --reprocessar-paciente "NOME DO PACIENTE"`
- **Planilha oficial 2026:** `python atualizar_planilha_oficial_2026.py`
- **Gerar executável `.exe` (opcional):** execute `gerar_exe.bat` (compila em pasta temporária local com todos os módulos do Painel CRIE e atualiza `PainelCRIE_GoData.exe`).
- **Criar atalho na Área de Trabalho (para qualquer usuário da equipe):** execute `Criar_Atalho_PainelCRIE.bat` uma única vez a partir da pasta compartilhada onde está `PainelCRIE_GoData.exe`. Sempre que o executável for atualizado no servidor, o atalho abrirá automaticamente a versão mais recente sem precisar reinstalar.
