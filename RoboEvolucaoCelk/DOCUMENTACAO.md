# Documentação Técnica (`DOCUMENTACAO.md`) — `RoboEvolucaoCelk`

## 1. Papel Arquitetural no Ecossistema RIE
Este projeto será a ponte automatizada entre:
- **Entrada:** aba `acompanhamento` da planilha Google (alimentada pela Etapa 3 de `RoboGoData_PlanilhaAntiga`), filtrando casos com `EVOLUÍDO = FALSE`.
- **Saída:** registro da evolução no prontuário do paciente no **Celk Saúde** e atualização de `EVOLUÍDO = TRUE` na planilha, liberando o paciente para o `RoboTirarnotaRIE`.

## 2. Diretrizes Técnicas Planejadas
- Seguir a arquitetura modular adotada em `RoboTirarnotaRIE/src/` (separando leitura de planilha, automação web Playwright, configuração segura e testes unitários).
- Implementar validação dupla do paciente (nome completo + data de nascimento / nome da mãe) e **modo assistido** obrigatório nas primeiras versões para evitar evoluções em prontuário incorreto.
- Documentar todas as telas e seletores do Celk Saúde em `docs/celk_fluxo.md` antes de automatizar a escrita.
