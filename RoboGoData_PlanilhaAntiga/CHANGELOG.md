# Histórico de Alterações (`CHANGELOG.md`) — `RoboGoData_PlanilhaAntiga`

---

## [2026-12-21] — Reformulação Institucional dos Documentos de Instrução RIE e Anexo Padrão
### Adicionado
- Documento anexável padrão `Documentos_Instrucao_RIE/Paciente_Sem_Historico_Vacinal.pdf` (e `.docx`) para que as salas de vacina anexem ao formulário quando o paciente não possuir registro vacinal na caderneta física, CELK ou SIPNI após esgotar todas as buscas.

### Alterado
- Reformulação visual e de conteúdo de `01_Guia_Completo_Salas_de_Vacina_Formulario_Novo_RIE`, `02_Resumo_de_Mesa_Salas_de_Vacina_RIE`, `03_Guia_Completo_Medicos_Prescritores_RIE` e `04_Resumo_de_Mesa_Medicos_Prescritores_RIE` (`.pdf` e `.docx`), adotando o timbre oficial da SMS Florianópolis / DVS / VE e formatação institucional da `Nota Técnica Nº 05/2026`.
- Incorporadas integralmente as revisões da equipe: fluxo estadual 2027 com lista fechada e necessidade de reenvio completo em caso de pendência (apenas nos guias de sala de vacina); busca prévia em caderneta física/CELK/SIPNI; ordem atualizada no guia 01 (Passo a Passo logo após a apresentação); critérios de NIC 2/3 e AIS (exigindo prescrição médica e retirando NIC 1); HPV4 em PVHA e PrEP acima de 45 anos sem limite máximo de idade; regra exclusiva de `>= 85` anos para VPC20 isolada; contraindicação de VPC20 para quem tem `2 doses VPP23` ou `1 VPC13/15 + 1 VPP23`; descrição obrigatória de imunossupressão terapêutica em doenças autoimunes/reumatológicas; esquemas diferenciados de HB, VTV/SCR, FA e Influenza com doses das salas de vacina; unificação das tabelas no guia médico (sem códigos de categoria, sem citações ao Go.Data e sem asteriscos órfãos).

## [2026-12-21] — Recompilação Automática do `PainelCRIE_GoData.exe` na Regra Permanente
### Alterado
- Adicionada à regra permanente (`AGENTS.md` e `.agents/rules/robo-rie-pmf.md`) a recompilação e atualização automática do `PainelCRIE_GoData.exe` via `gerar_exe.bat` sempre que qualquer script principal do painel for modificado.

## [2026-12-21] — Instalador de Atalho na Área de Trabalho (`Criar_Atalho_PainelCRIE.bat`)
### Adicionado
- Script `Criar_Atalho_PainelCRIE.bat` para que qualquer pessoa da equipe crie com um clique o atalho `Painel CRIE - Go.Data` na própria Área de Trabalho apontando para o executável no servidor (sem precisar reinstalar quando as regras forem atualizadas).

## [2026-12-21] — Script de Build e Recompilação do `PainelCRIE_GoData.exe`
### Adicionado
- Script `gerar_exe.bat` para recompilar o executável `PainelCRIE_GoData.exe` com todos os módulos atualizados (triagem, digitação, conferência Go.Data e planilha oficial), mantendo o `.exe` fora do controle de versão (`.gitignore`).

## [2026-12-21] — Exclusão de Hepatite B e Tríplice Viral na Codificação
### Alterado
- Em `triagem_planilha.py`: `mapear_imunobiologicos` deixou de listar `Vacina hepatite B recombinante (HB)` e `Vacina sarampo, caxumba e rubéola (tríplice viral)` na coluna `Imunobiológicos solicitados` no momento da codificação (mantendo as demais vacinas válidas sem alerta e bloqueando como `PENDÊNCIA` se forem as únicas vacinas pedidas).

## [2026-12-21] — Regras de Prescrição/Prematuridade e Proteção na Conferência Go.Data
### Adicionado
- Em `triagem_planilha.py`: reforço da regra obrigatória de descrição da(s) vacina(s) solicitada(s) na prescrição médica (agora também bloqueando prescrições ilegíveis ao OCR fora das exceções de PrEP cat. 60 e COVID cat. 59 com 2 cadernetas).
- Em `triagem_planilha.py`: suporte ampliado de formatos de idade gestacional e peso ao nascimento (`32+6`, `32 6/7`, `32s6d`, `P.N.`, `kg`/`g`) e bloqueio quando prescrição de RN prematuro solicitando Hexa estiver ilegível, sem IG/peso ou fora do critério (`< 33` semanas [até 32s6d] ou `< 1500g`).
- Em `conferir_avaliacoes_godata.py`: leitura dinâmica de todos os blocos `VACINA 1..N` e da coluna `Mês de entrada` na aba `acompanhamento` (compatível com 6, 7 ou mais campos de vacina) e parâmetro opcional `--reprocessar-paciente`.

### Alterado
- Em `conferir_avaliacoes_godata.py`: conferência no Go.Data restrita **exclusivamente** a casos com `CLASSIFICAÇÃO GO.DATA` em branco ou `AGUARDANDO ANÁLISE`, preservando 100% dos casos já classificados e eventuais alterações manuais.
- Em `conferir_avaliacoes_godata.py`: regra de marcação de vacinas como `Negada` na aba `acompanhamento` ajustada para considerar **apenas vacinas listadas na coluna K (`Imunobiológicos solicitados`)**, sem incluir vacinas extras que constem somente na prescrição médica.

### Corrigido
- Em `triagem_planilha.py`: corrigida a prioridade de identificação em `_chave_e_rotulo_vacina_triagem` para reconhecer `Hexa acelular` e `Imunoglobulinas` antes de componentes isolados (`HB`, `Hib`, `DTPa`, `VIP`), evitando falsos bloqueios em pedidos de Hexa.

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
