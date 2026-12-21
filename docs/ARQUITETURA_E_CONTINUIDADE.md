# Arquitetura e Guia de Continuidade Técnica

Este documento detalha a arquitetura do ecossistema **`robo-rie-pmf`**, como os projetos se integram entre si e quais são os próximos passos técnicos recomendados.

---

## 1. Mapa de Integrações Externas

| Sistema / Serviço | Tecnologia de Integração | Projetos que Utilizam | Tipo de Acesso |
| :--- | :--- | :--- | :--- |
| **Google Sheets** | `gspread` + `google-auth` (Service Account) | `RoboGoData_PlanilhaAntiga`, `RoboGoData`, `RoboTirarnotaRIE` | Leitura e escrita |
| **Google Drive** | `google-api-python-client` (`drive.readonly`) / `gdown` | `RoboGoData_PlanilhaAntiga`, `RoboGoData` | Somente leitura (download de prescrições e cadernetas) |
| **Go.Data (API REST)** | `urllib.request` (`/api/users/login`, `/api/outbreaks/...`) | `RoboGoData_PlanilhaAntiga` (`triagem_planilha.py`, `conferir_avaliacoes_godata.py`) | Somente leitura |
| **Go.Data (Web UI)** | `playwright` (Chromium / Edge / Chrome) | `RoboGoData_PlanilhaAntiga` (`teste_pessoal.py`), `RoboGoData` (`teste_pessoal.py`) | Escrita (criação de casos aprovados) |
| **SIES (`sies.saude.gov.br`)** | `playwright` (navegador visível) | `RoboTirarnotaRIE` (`src/sies_bot.py`) | Escrita (pedido externo, autorizações e emissão de NFM) |
| **SMTP (Gmail / Workspace)** | `smtplib` + `email.mime` (STARTTLS porta 587) | `RoboTirarnotaRIE` (`src/email_service.py`) | Envio de e-mails HTML aos Centros de Saúde |
| **OCR Local Offline** | Windows Runtime OCR (via PowerShell) + `pypdf` + `Pillow` | `RoboGoData_PlanilhaAntiga` (`triagem_planilha.py`) | Local / offline |
| **Celk Saúde** | Exportação manual (`.xlsx`/`.csv` de D2) + automação futura | `RoboTirarnotaRIE` (leitura), `RoboEvolucaoCelk` (futuro) | Leitura hoje; escrita planejada |

---

## 2. Fluxo de Dados Entre Projetos

1. **Entrada (`ORIGINAL`):** Os Centros de Saúde preenchem o formulário Google de Requisição de Imunobiológicos Especiais, alimentando a aba `ORIGINAL` da planilha de trabalho.
2. **Triagem e Codificação (`RoboGoData_PlanilhaAntiga/triagem_planilha.py`):**
   - Lê linhas novas sem marcador `STATUS TRIAGEM`.
   - Baixa prescrição e caderneta do Drive, extrai texto (PDF digital ou OCR nativo do Windows), valida nome do paciente, CRM/COREN, indicação clínica, doses de Pneumo 23, faixa etária e duplicatas ativas.
   - Grava novas linhas na aba `CODIFICADO` com os textos exatos do Go.Data (`godata_listas_cache.json`) e marca a `ORIGINAL` como `Codificado - DD/MM/AAAA HH:MM`.
3. **Digitação no Go.Data (`RoboGoData_PlanilhaAntiga/teste_pessoal.py` ou `RoboGoData/teste_pessoal.py`):**
   - Filtra linhas aprovadas (`OK` ou `SEGUNDA TRIAGEM = ok`) ainda não inseridas.
   - Preenche as 4 abas do Go.Data, anexa prescrição e caderneta, trata alerta de possíveis duplicatas, captura o `ID GO.DATA` e grava status + data/hora na planilha.
4. **Conferência de Avaliações (`RoboGoData_PlanilhaAntiga/conferir_avaliacoes_godata.py`):**
   - Consulta a API do Go.Data pelos IDs inseridos.
   - Atualiza colunas `X–AC` na `CODIFICADO` e repassa casos `Aprazado`/`Negado` para a aba `acompanhamento` (sem duplicar).
5. **Planilha Oficial (`RoboGoData_PlanilhaAntiga/atualizar_planilha_oficial_2026.py`):**
   - Sincroniza `CODIFICADO` com as abas `Respostas 2026` e `Inseridos no SIALE` da planilha oficial.
6. **Evolução no Prontuário (`RoboEvolucaoCelk/` — planejado):**
   - Registrará a liberação/negativa no prontuário do paciente no Celk Saúde e marcará `EVOLUÍDO = TRUE` na aba `acompanhamento`.
7. **Emissão de Nota no SIES e Envio aos CSs (`RoboTirarnotaRIE/`):**
   - Lê casos com `EVOLUÍDO = TRUE` e `Nº da NOTA` vazio, soma o relatório de `D2`, emite a NFM no SIES, salva/imprime o boleto PDF, dispara o e-mail HTML padronizado ao Centro de Saúde e atualiza a planilha (`Autorizada` → `Dose enviada`, gravando nº da nota ou `X`).

---

## 3. Roadmap Técnico Sugerido (Próximos Passos)

1. **Unificação gradual de `RoboGoData` e `RoboGoData_PlanilhaAntiga`:** Quando a transição para o formulário/planilha `RIE 2027` ocorrer, migrar a camada de triagem, conferência e painel gráfico para suportar ambos os layouts via configuração.
2. **Desenvolvimento do `RoboEvolucaoCelk`:** Mapear as telas do Celk Saúde (similar ao que foi feito em `RoboTirarnotaRIE/docs/sies_fluxo.md`) e implementar o robô de evolução assistida.
3. **Cobertura de testes automatizados:** Expandir testes unitários (`unittest` / `pytest`) para as regras clínicas de `triagem_planilha.py` (atualmente apenas `RoboTirarnotaRIE` possui suíte automatizada em `tests/test_core.py`).
4. **Empacotamento padronizado:** Automatizar a geração de executáveis Windows (`.exe`) via PyInstaller com scripts `.bat` em todos os projetos que possuam interface gráfica.
