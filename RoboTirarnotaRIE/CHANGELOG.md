# Histórico de Alterações (`CHANGELOG.md`) — `RoboTirarnotaRIE`

---

## [2026-12-21] — Documentação Padronizada e Regra Permanente
### Adicionado
- Arquivos `CHANGELOG.md`, `DOCUMENTACAO.md`, `INSTALACAO.md` e `PROGRESSO.md` em português.

## [2026-12-21] — Publicação Inicial Sanitizada no GitHub
### Adicionado
- Arquivo `.env.example` e `README.md` ampliado com instruções completas em português.

### Segurança
- Removidos ID real da planilha Google, e-mail real de remetente e assinatura pessoal padrão em `src/config_manager.py`, `src/email_service.py` e `src/app_ui.py`.
- Anonimizados todos os nomes de pacientes e operadores nos testes unitários (`tests/test_core.py`), mantendo 100% dos 4 testes passando.
