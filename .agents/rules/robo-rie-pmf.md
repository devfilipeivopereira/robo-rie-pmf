---
trigger: always_on
---

# Regra Permanente de Trabalho — Repositório `robo-rie-pmf`

Esta regra aplica-se automaticamente a todos os projetos deste repositório (`RoboGoData_PlanilhaAntiga`, `RoboGoData`, `RoboTirarnotaRIE` e `RoboEvolucaoCelk`).

## Rotina Automática ao Concluir Qualquer Alteração

Sempre que concluir uma alteração, correção, melhoria ou nova funcionalidade, executar automaticamente (sem interromper o fluxo com confirmações desnecessárias):

1. **Testar e validar:** executar `python -m compileall -q` e todos os testes automatizados disponíveis (`unittest`, `--dry-run`, etc.). Em alterações nos scripts do Painel CRIE (`RoboGoData_PlanilhaAntiga`: `painel_crie.py`, `triagem_planilha.py`, `teste_pessoal.py`, `conferir_avaliacoes_godata.py`, `atualizar_planilha_oficial_2026.py`), recompilar automaticamente o `PainelCRIE_GoData.exe` via `gerar_exe.bat` no servidor para que todos os atalhos da Área de Trabalho da equipe recebam a versão nova (mantendo o `.exe` fora do Git).
2. **Atualizar documentação em português:** manter atualizados todos os arquivos afetados no projeto e na raiz:
   - `README.md` — apresentação e funcionamento do projeto.
   - `CHANGELOG.md` — histórico das alterações com datas (`AAAA-MM-DD`).
   - `DOCUMENTACAO.md` — documentação técnica.
   - `INSTALACAO.md` — instalação, dependências e configurações.
   - `PROGRESSO.md` — estado atual, pendências e próximos passos com contexto completo para que outra IA ou desenvolvedor continue exatamente de onde paramos.
3. **Segurança obrigatória (repositório público):** nunca enviar senhas, tokens, credenciais, arquivos `.env`, `credenciais.json`, `service_account.json`, `config_painel.json`, `config/settings.json`, IDs reais de planilhas, dados pessoais de pacientes, logs, anexos temporários, prints de erro ou executáveis `.exe`.
4. **Sincronização segura com o GitHub:**
   - Verificar atualizações remotas (`git fetch origin` e `git pull --rebase origin main`) antes de enviar, preservando o trabalho de outros colaboradores.
   - Nunca usar `--force`, nunca apagar históricos e nunca sobrescrever alterações de terceiros.
   - Executar `git add` dos arquivos pertinentes, `git commit` com mensagem clara e descritiva em português e `git push origin main`.
5. **Confirmar envio:** verificar no GitHub que o commit foi publicado corretamente. Em caso de erro, tentar resolver automaticamente; se precisar de ação do usuário, explicar em linguagem simples.
6. **Resumo final obrigatório:** apresentar sempre o checklist abaixo marcando com `✅` somente o que foi realmente concluído:
   - ✅ Alterações realizadas
   - ✅ Testes executados
   - ✅ Documentação atualizada
   - ✅ Commit realizado
   - ✅ Push realizado
   - ✅ GitHub sincronizado
   - 🔗 Link do último commit
