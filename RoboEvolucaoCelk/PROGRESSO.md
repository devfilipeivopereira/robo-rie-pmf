# Progresso e Continuidade (`PROGRESSO.md`) — `RoboEvolucaoCelk`

> **Última atualização:** 2026-12-21  
> **Status atual:** **Em planejamento (pasta reservada, sem código ainda)**

## 1. O Que Já Existe
- Pasta criada no ambiente local e no repositório GitHub com estrutura completa de documentação (`README.md`, `CHANGELOG.md`, `DOCUMENTACAO.md`, `INSTALACAO.md`, `PROGRESSO.md`) e modelo `.env.example`.

## 2. Próximos Passos para Iniciar o Desenvolvimento
1. Mapear manualmente as telas de login, busca de paciente e tela de evolução do Celk Saúde, salvando o roteiro técnico em `docs/celk_fluxo.md`.
2. Definir junto à equipe de Imunização os textos padrão de evolução para vacinas `Autorizada`, `Parcialmente autorizada` e `Negada`.
3. Criar protótipo inicial em Playwright (navegador visível e modo assistido com confirmação antes de salvar).
4. Integrar leitura e marcação da coluna `EVOLUÍDO` na aba `acompanhamento` do Google Sheets.
5. Criar testes unitários para formatação dos textos de evolução e filtros da planilha.
