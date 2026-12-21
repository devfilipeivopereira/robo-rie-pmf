# Progresso e Continuidade (`PROGRESSO.md`) — `RoboGoData_PlanilhaAntiga`

> **Última atualização:** 2026-12-21  
> **Status atual:** **Em produção / operacional**

## 1. O Que Está Funcionando
- **Painel CRIE (`painel_crie.py`):** operacional nas 4 etapas, com indicadores ao vivo, log colorido, botão de configurações locais (`config_painel.json`, ignorado pelo Git) e suporte a empacotamento `.exe`.
- **Etapa 1 (`triagem_planilha.py`):** modo incremental, OCR offline do Windows, reorganização de anexos invertidos e todas as regras clínicas vigentes (PrEP/COREN, CRM, Pneumo 20 × Pneumo 23, idade `>= 85`, Asma CID J45, categoria 59 e duplicatas ativas).
- **Etapa 2 (`teste_pessoal.py`):** digitação de casos aprovados no Go.Data com auditoria pré-salvamento, captura de `ID GO.DATA` e tratamento de `Possible duplicates`.
- **Etapa 3 (`conferir_avaliacoes_godata.py`):** consulta API Go.Data em modo somente leitura, preenchimento das colunas `X–AC` e repasse para aba `acompanhamento` (incluindo destaque rosa bebê para Pneumo 20 em `< 5` anos).
- **Etapa 4 (`atualizar_planilha_oficial_2026.py`):** atualização de `Respostas 2026` e `Inseridos no SIALE`.
- **Versão no GitHub:** 100% sanitizada usando `env_loader.py` + `.env.example`, validada com `python -m compileall`.

## 2. Pendências e Próximos Passos
1. Criar suíte de testes unitários (`tests/`) cobrindo todas as regras clínicas de `triagem_planilha.py` com dados estritamente fictícios.
2. Externalizar nomes de colunas e abas em um arquivo de esquema para facilitar a migração para o formulário `RIE 2027`.
3. Consolidar scripts utilitários antigos (`atualizar_robo.py`, `salvar.py`, `teste_robo.py`) em uma pasta `scripts_auxiliares/` quando conveniente.

## 3. Pontos de Atenção para Quem Continuar
- Nunca alterar `triagem_planilha.py` ou `conferir_avaliacoes_godata.py` para gravar/modificar registros no Go.Data (devem permanecer estritamente somente leitura).
- Nunca remover o modo incremental (`STATUS TRIAGEM`) da aba `ORIGINAL`.
- Sempre testar alterações com `python -m compileall -q .` e `python triagem_planilha.py --dry-run` antes de rodar em produção.
