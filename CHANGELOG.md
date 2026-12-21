# Histórico de Alterações (`CHANGELOG.md`) — `robo-rie-pmf`

Todas as mudanças relevantes nos projetos deste repositório são registradas neste arquivo em ordem cronológica reversa.

---

## [2026-12-21] — Regra Permanente de Sincronização e Documentação Padronizada
### Adicionado
- Regra permanente de trabalho configurada no Antigravity (`.agents/rules/robo-rie-pmf.md`) e consolidada em [`AGENTS.md`](./AGENTS.md) para automatizar testes, atualização de documentação, verificação de segurança e sincronização com o GitHub ao final de cada entrega.
- Conjunto completo de documentação padrão em português na raiz e em cada um dos 4 projetos:
  - `README.md` (apresentação e funcionamento)
  - `CHANGELOG.md` (histórico com datas)
  - `DOCUMENTACAO.md` (documentação técnica)
  - `INSTALACAO.md` (instalação, dependências e configurações)
  - `PROGRESSO.md` (estado atual, pendências e continuidade para outra IA/desenvolvedor)

### Alterado
- Atualizado `README.md` principal e dos subprojetos com links diretos para toda a documentação padronizada.

---

## [2026-12-21] — Estrutura Inicial e Publicação no GitHub (`1aafe3a`)
### Adicionado
- Estruturação dos 4 projetos do ecossistema RIE/CRIE em pastas dedicadas:
  - `RoboGoData_PlanilhaAntiga` (Suite CRIE 2026 em 4 etapas + Painel GUI + `Documentos_Instrucao_RIE`)
  - `RoboGoData` (Automação Go.Data para planilha nova `RIE 2027`)
  - `RoboTirarnotaRIE` (Aplicativo desktop para SIES, D2, e-mail HTML e atualização de planilha, com testes unitários)
  - `RoboEvolucaoCelk` (Pasta reservada e documentada para automação futura no Celk Saúde)
- Documentação compartilhada em `docs/` (`ARQUITETURA_E_CONTINUIDADE.md` e `tabela_de_mapeamento.xlsx`).
- Módulo leve `env_loader.py` e modelos `.env.example` para carregar credenciais e IDs de planilha fora do código-fonte.
- `.gitignore` global e por projeto para impedir versionamento de credenciais, dados pessoais de pacientes, logs, anexos e executáveis.

### Segurança
- Removidas todas as credenciais, senhas, IDs reais de planilhas Google, e-mails pessoais/institucionais e nomes reais de testes antes da publicação no repositório público.
