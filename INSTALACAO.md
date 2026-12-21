# Guia Geral de Instalação e Configuração (`INSTALACAO.md`) — `robo-rie-pmf`

Este guia explica como preparar um novo computador (Windows 10 ou Windows 11) para executar ou continuar o desenvolvimento de qualquer projeto do repositório **`robo-rie-pmf`**.

Para instruções específicas de cada robô, consulte também o arquivo `INSTALACAO.md` dentro da pasta do projeto desejado.

---

## 1. Pré-requisitos do Sistema

1. **Sistema Operacional:** Windows 10 ou Windows 11 (64 bits).
   - *Motivo:* a triagem de anexos utiliza OCR nativo offline do Windows, e o `RoboTirarnotaRIE` suporta impressão local de boletos PDF no Windows.
2. **Python 3.11 ou superior:**
   - Baixe em https://www.python.org/downloads/
   - Na instalação, marque obrigatoriamente **"Add python.exe to PATH"**.
3. **Git (para baixar e atualizar o código):**
   - Baixe em https://git-scm.com/download/win (ou use MinGit portátil caso não tenha permissão de administrador).

---

## 2. Clonar o Repositório

```powershell
git clone https://github.com/devfilipeivopereira/robo-rie-pmf.git
cd robo-rie-pmf
```

---

## 3. Instalar Dependências do Projeto Escolhido

Recomenda-se criar um ambiente virtual (`.venv`) separado dentro da pasta de cada projeto:

### A) `RoboGoData_PlanilhaAntiga` (Suite CRIE 2026)
```powershell
cd RoboGoData_PlanilhaAntiga
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
Copy-Item .env.example .env
```

### B) `RoboGoData` (Planilha Nova — RIE 2027)
```powershell
cd RoboGoData
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
Copy-Item .env.example .env
```

### C) `RoboTirarnotaRIE` (Etapa Final — SIES + D2 + E-mail)
Basta executar `instalar.bat` dentro de `RoboTirarnotaRIE/`, ou manualmente:
```powershell
cd RoboTirarnotaRIE
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

---

## 4. Configurar Credenciais Locais (Nunca Enviar ao GitHub)

### 4.1 Conta de Serviço Google (Sheets e Drive)
1. Acesse o [Google Cloud Console](https://console.cloud.google.com/).
2. Ative as APIs **Google Sheets API** e **Google Drive API**.
3. Crie uma **Conta de Serviço** → aba **Chaves** → **Criar nova chave (JSON)**.
4. Salve o arquivo JSON localmente como:
   - `RoboGoData_PlanilhaAntiga/credenciais.json` (para a Suite 2026);
   - `RoboGoData/credenciais.json` (para a planilha RIE 2027);
   - `RoboTirarnotaRIE/credentials/service_account.json` (para o app SIES/E-mail).
5. Compartilhe as planilhas Google como **Editor** com o endereço `client_email` presente dentro desse JSON.

### 4.2 Variáveis de Ambiente (`.env`) e Configurações do App
- Em `RoboGoData_PlanilhaAntiga/.env` e `RoboGoData/.env`, preencha usuário/senha do Go.Data e os IDs das planilhas (conforme comentários no `.env.example`).
- Em `RoboTirarnotaRIE`, abra o app (`executar.bat` ou `python main.py`) e configure Google Sheets, SMTP (Senha de App do Gmail/Workspace), SIES, e-mails dos CSs e vacinas na aba **Configurações & Testes** (salvo localmente em `config/settings.json`).

---

## 5. Verificação da Instalação

Na raiz do repositório, valide que tudo está instalado corretamente:

```powershell
# Validar sintaxe de todos os scripts
python -m compileall -q RoboGoData_PlanilhaAntiga RoboGoData RoboTirarnotaRIE

# Rodar testes automatizados do RoboTirarnotaRIE
python -m unittest discover -s RoboTirarnotaRIE/tests -v
```
