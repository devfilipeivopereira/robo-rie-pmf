# Histórico de Alterações (`CHANGELOG.md`) — `RoboGoData_PlanilhaAntiga`

---

## [2026-12-21] — Documentação Padronizada e Regra Permanente
### Adicionado
- Arquivos `CHANGELOG.md`, `DOCUMENTACAO.md`, `INSTALACAO.md` e `PROGRESSO.md` em português.
- Regra permanente de sincronização com o GitHub configurada no workspace e no repositório (`AGENTS.md`).

## [2026-12-21] — Publicação Inicial Sanitizada no GitHub
### Adicionado
- Carregador leve `env_loader.py` e modelo `.env.example` para remover credenciais e IDs de planilha do código-fonte.
- `requirements.txt`, `.gitignore` e `README.md` completo.
- Inclusão dos manuais e notas técnicas em `Documentos_Instrucao_RIE/` e do cache público `godata_listas_cache.json`.

### Segurança
- Removidos e-mail/senha padrão do Go.Data, IDs das planilhas Google e `OUTBREAK_ID` hardcoded em `painel_crie.py`, `triagem_planilha.py`, `teste_pessoal.py`, `conferir_avaliacoes_godata.py` e `atualizar_planilha_oficial_2026.py`.
