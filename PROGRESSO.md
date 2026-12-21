# Progresso Geral e Continuidade (`PROGRESSO.md`) — `robo-rie-pmf`

> **Última atualização:** 2026-12-21  
> **Objetivo deste arquivo:** permitir que qualquer desenvolvedor ou inteligência artificial retome o trabalho exatamente de onde paramos, sem perder contexto.

---

## 1. Estado Atual dos Projetos

| Projeto | Status | Resumo do Ponto Atual |
| :--- | :--- | :--- |
| **`RoboGoData_PlanilhaAntiga`** | **Em produção / ativo** | Todas as 4 etapas e o Painel CRIE (`painel_crie.py`) ativos. Regras de vacina obrigatória na prescrição, RN prematuro (`< 33s` ou `< 1500g` com IG+peso na prescrição) e omissão de Hepatite B (HB) e Tríplice Viral na codificação implementadas; conferência Go.Data restrita a `AGUARDANDO ANÁLISE`/vazio, com layout dinâmico (`VACINA 1..N`) e `Negada` restrita à coluna K. |
| **`RoboGoData`** | **Funcional / validado em testes** | Script principal (`teste_pessoal.py`) pronto para o layout `RIE 2027`, validado em lote de testes (`TESTE 1` a `TESTE 9`), sanitizado com `.env` e validado com `compileall`. |
| **`RoboTirarnotaRIE`** | **Implementado / pronto para implantação** | Arquitetura modular completa (`src/`), catálogo SIES (`data/sies_catalogo.json`), fluxo SIES mapeado (`docs/sies_fluxo.md`) e **4 testes unitários passando** (`tests/test_core.py`). Pendente apenas configuração local de credenciais/e-mails dos CSs e validação assistida de impressão em produção. |
| **`RoboEvolucaoCelk`** | **Em planejamento** | Pasta estruturada e documentada com escopo, `.env.example` e próximos passos; código ainda não iniciado. |

---

## 2. O Que Já Foi Concluído Recentemente (2026-12-21)

- [x] Todos os 4 projetos organizados em pastas próprias no repositório público `https://github.com/devfilipeivopereira/robo-rie-pmf`.
- [x] Sanitização completa do código-fonte: remoção de senhas hardcoded, logins, IDs de planilhas reais, e-mails pessoais/institucionais e nomes reais em testes unitários, substituídos por leitura de `.env` (`env_loader.py`) e configuração local.
- [x] Configuração de `.gitignore` na raiz e em cada subprojeto + `.env.example` em todos os projetos.
- [x] Instalação do Git (MinGit) e GitHub CLI (`gh`) no ambiente do usuário com autenticação ativa.
- [x] Criação da regra permanente de trabalho no Antigravity (`.agents/rules/robo-rie-pmf.md` e `AGENTS.md`) garantindo testes, atualização de documentação (`README.md`, `CHANGELOG.md`, `DOCUMENTACAO.md`, `INSTALACAO.md`, `PROGRESSO.md`), verificação de segurança e sincronização automática com o GitHub.

---

## 3. Pendências Atuais e Próximos Passos Prioritários

1. **`RoboTirarnotaRIE` (Prioridade Alta):**
   - Preencher localmente (fora do Git, em `config/settings.json`) os e-mails de todos os Centros de Saúde e a Senha de App SMTP.
   - Executar os primeiros lotes em modo assistido no SIES e validar a impressão automática do PDF de boleto (`boletonfm.asp`) na impressora da unidade.
2. **`RoboEvolucaoCelk` (Prioridade Média):**
   - Mapear as telas e seletores do Celk Saúde (documentando em `RoboEvolucaoCelk/docs/celk_fluxo.md`).
   - Definir os textos-padrão de evolução no prontuário e construir o protótipo inicial em Playwright.
3. **`RoboGoData_PlanilhaAntiga` (Melhoria Contínua):**
   - Criar testes unitários automatizados para as regras clínicas de triagem em `triagem_planilha.py` (PrEP/COREN, Pneumo 20 × Pneumo 23, idade `>= 85`, Asma CID J45, categoria 59, duplicatas ativas).
4. **`RoboGoData` (Transição 2027):**
   - Quando a planilha `RIE 2027` substituir a de 2026, portar para `RoboGoData` a captura de `ID GO.DATA`, a conferência de avaliações via API e a interface gráfica do Painel CRIE.

---

## 4. Orientações Rápidas para Quem Retomar o Trabalho

1. Leia [`AGENTS.md`](./AGENTS.md) antes de fazer qualquer alteração.
2. Consulte o `PROGRESSO.md` dentro da pasta do projeto específico em que for trabalhar.
3. Nunca versione `.env`, `credenciais.json`, `config/settings.json`, `config_painel.json`, logs ou anexos de pacientes.
4. Ao terminar, execute os comandos de validação de `AGENTS.md`, atualize os 5 documentos afetados e sincronize com o GitHub (sem force push).
