# RoboEvolucaoCelk — Automação de Evolução no Celk Saúde (Em Planejamento)

Pasta reservada para o projeto de automação das evoluções de imunobiológicos especiais no prontuário eletrônico **Celk Saúde** (ponte entre a aprovação no Go.Data e a etapa final de emissão de notas no `RoboTirarnotaRIE`).

---

## 1. Objetivo e Funcionalidades Planejadas

- Ler da planilha de acompanhamento (`acompanhamento` / Google Sheets) os casos já avaliados pelo CRIE (`Aprazado` / `Negado`) cujo campo `EVOLUÍDO` ainda esteja desmarcado (`FALSE`).
- Abrir o sistema **Celk Saúde** via navegador automatizado (Playwright), localizar o prontuário do paciente com segurança (validação de nome completo + data de nascimento / nome da mãe).
- Registrar a evolução padronizada informando a autorização ou negativa das vacinas especiais solicitadas.
- Marcar automaticamente `EVOLUÍDO = TRUE` e o responsável na planilha após confirmação do salvamento, liberando o paciente para o `RoboTirarnotaRIE`.

---

## 2. Tecnologias Previstas

- **Linguagem:** Python 3.11+
- **Automação Web:** Playwright (navegador visível / modo assistido)
- **Planilhas Google:** `gspread` + `google-auth` (Service Account)
- **Configuração Segura:** variáveis de ambiente via `.env` (sem senhas no código)

---

## 3. Dependências Previstas

Quando o desenvolvimento iniciar, criar `requirements.txt` contendo inicialmente:
- `playwright`
- `gspread`
- `google-auth`

---

## 4. Instalação e Configuração Futura

1. Criar ambiente virtual Python (`python -m venv .venv`).
2. Copiar `.env.example` para `.env` e preencher as credenciais locais do Celk Saúde e o ID da planilha Google.
3. Adicionar o arquivo `credenciais.json` (Service Account do Google) localmente (nunca versionar no Git).

---

## 5. Como Executar em Outro Computador

*(Seção será preenchida com os comandos exatos assim que o primeiro protótipo executável for criado.)*

---

## 6. Estado Atual do Desenvolvimento e Próximos Passos

### Estado Atual
- **Em planejamento inicial:** pasta criada no ambiente de trabalho, ainda sem código-fonte implementado.

### Próximos Passos
1. Mapear as telas, seletores e fluxo de busca/evolução no Celk Saúde (criando um documento `docs/celk_fluxo.md`, seguindo o mesmo padrão de `RoboTirarnotaRIE/docs/sies_fluxo.md`).
2. Definir os textos padrão de evolução para casos `Autorizada`, `Parcialmente autorizada` e `Negada`.
3. Implementar o protótipo em modo assistido (com confirmação visual antes de salvar no prontuário).
4. Integrar a leitura/atualização da coluna `EVOLUÍDO` na planilha de acompanhamento.
