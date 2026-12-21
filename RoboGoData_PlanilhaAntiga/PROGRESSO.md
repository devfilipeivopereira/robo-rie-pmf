# Progresso e Continuidade (`PROGRESSO.md`) — `RoboGoData_PlanilhaAntiga`

> **Última atualização:** 2026-12-21  
> **Status atual:** **Em produção / operacional**

## 1. O Que Está Funcionando
- **Painel CRIE (`painel_crie.py`):** operacional nas 4 etapas, com indicadores ao vivo, log colorido, botão de configurações locais (`config_painel.json`, ignorado pelo Git), script `gerar_exe.bat` para recompilação automática do `PainelCRIE_GoData.exe` (gravada na regra permanente) e instalador de atalho `Criar_Atalho_PainelCRIE.bat` para a Área de Trabalho da equipe.
- **Etapa 1 (`triagem_planilha.py`):** modo incremental, OCR offline do Windows, reorganização de anexos invertidos e todas as regras clínicas vigentes (PrEP/COREN, CRM, vacina solicitada obrigatória na prescrição médica inclusive com bloqueio de prescrição ilegível, RN prematuro para Hexa exigindo IG e peso `< 33s` [até 32s6d] ou `< 1500g`, omissão de `Vacina hepatite B recombinante (HB)` e `Vacina sarampo, caxumba e rubéola (tríplice viral)` na codificação, Pneumo 20 × Pneumo 23, idade `>= 85`, Asma CID J45, categoria 59 e duplicatas ativas). Corrigida prioridade de identificação de `Hexa acelular` antes de `HB` na conferência de vacinas.
- **Etapa 2 (`teste_pessoal.py`):** digitação de casos aprovados no Go.Data com auditoria pré-salvamento, captura de `ID GO.DATA` e tratamento de `Possible duplicates`.
- **Etapa 3 (`conferir_avaliacoes_godata.py`):** consulta API Go.Data em modo somente leitura **exclusivamente para casos com classificação vazia ou `AGUARDANDO ANÁLISE`** (protegendo alterações manuais nos casos já avaliados), mapeia dinamicamente todos os blocos `VACINA 1..N` (suportando 6, 7 ou mais vacinas e preservando `Mês de entrada`), inclui como `Negada` apenas vacinas da coluna K (`Imunobiológicos solicitados`) sem puxar extras da prescrição médica, destaca `Pneumo 20` em `< 5` anos e oferece `--reprocessar-paciente`.
- **Etapa 4 (`atualizar_planilha_oficial_2026.py`):** atualização de `Respostas 2026` e `Inseridos no SIALE`.
- **Documentos de Instrução (`Documentos_Instrucao_RIE/`):** guias completos e resumos de mesa de 1 página para Salas de Vacina (`01`, `02`) e Médicos Prescritores (`03`, `04`), além do anexo padrão `Paciente_Sem_Historico_Vacinal.pdf` (e `.docx`), todos padronizados com o timbre oficial da SMS Florianópolis / DVS / VE (estilo Nota Técnica) e atualizados conforme Manual CRIE 6ª ed., NT nº 05/2026 (VPC20), NT nº 32/2026 (NIC 2/3) e NTC nº 10/2026 (HPV4 em PVHA/PrEP > 45 anos).
- **Versão no GitHub:** 100% sanitizada usando `env_loader.py` + `.env.example`, validada com `python -m compileall`.

## 2. Pendências e Próximos Passos
1. Criar suíte de testes unitários (`tests/`) cobrindo todas as regras clínicas de `triagem_planilha.py` com dados estritamente fictícios.
2. Externalizar nomes de colunas e abas em um arquivo de esquema para facilitar a migração para o formulário `RIE 2027`.
3. Consolidar scripts utilitários antigos (`atualizar_robo.py`, `salvar.py`, `teste_robo.py`) em uma pasta `scripts_auxiliares/` quando conveniente.

## 3. Pontos de Atenção para Quem Continuar
- Nunca alterar `triagem_planilha.py` ou `conferir_avaliacoes_godata.py` para gravar/modificar registros no Go.Data (devem permanecer estritamente somente leitura).
- Nunca remover o modo incremental (`STATUS TRIAGEM`) da aba `ORIGINAL`.
- Sempre testar alterações com `python -m compileall -q .` e `python triagem_planilha.py --dry-run` antes de rodar em produção.
