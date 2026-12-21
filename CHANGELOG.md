# Histórico de Alterações (`CHANGELOG.md`) — `robo-rie-pmf`

Todas as mudanças relevantes nos projetos deste repositório são registradas neste arquivo em ordem cronológica reversa.

---

## [2026-12-21] — Recompilação Automática do `PainelCRIE_GoData.exe` na Regra Permanente
### Alterado
- Gravada nas regras permanentes (`.agents/rules/robo-rie-pmf.md` e `AGENTS.md`) a obrigação de recompilar e atualizar automaticamente o `PainelCRIE_GoData.exe` no servidor sempre que qualquer regra do Painel CRIE for alterada, garantindo atualização automática para todos os atalhos da Área de Trabalho da equipe (mantendo o `.exe` fora do Git).

## [2026-12-21] — Instalador de Atalho na Área de Trabalho (`Criar_Atalho_PainelCRIE.bat`)
### Adicionado
- **`RoboGoData_PlanilhaAntiga/Criar_Atalho_PainelCRIE.bat`:** cria automaticamente o atalho `Painel CRIE - Go.Data` na Área de Trabalho de qualquer operador, apontando dinamicamente para a pasta compartilhada onde o executável reside.

## [2026-12-21] — Script de Build do `PainelCRIE_GoData.exe`
### Adicionado
- **`RoboGoData_PlanilhaAntiga/gerar_exe.bat`:** script automatizado para compilar `PainelCRIE_GoData.exe` via PyInstaller incluindo todas as novas regras de triagem e conferência (mantendo o `.exe` fora do Git).

## [2026-12-21] — Exclusão de Hepatite B e Tríplice Viral na Codificação
### Alterado
- **`RoboGoData_PlanilhaAntiga/triagem_planilha.py`:** `Vacina hepatite B recombinante (HB)` e `Vacina sarampo, caxumba e rubéola (tríplice viral)` não são mais listadas na coluna `Imunobiológicos solicitados` durante a codificação.

## [2026-12-21] — Regras de Triagem (Prescrição/Prematuridade) e Proteção na Conferência Go.Data
### Alterado
- **`RoboGoData_PlanilhaAntiga/triagem_planilha.py`:** reforçadas as regras obrigatórias de vacina descrita na prescrição médica (incluindo bloqueio quando ilegível ao OCR) e de RN prematuro solicitando Hexa (`IG` e `peso` obrigatórios na prescrição; `< 33` semanas [até 32s6d] ou `< 1500g`), ampliando formatos de IG/peso aceitos e corrigindo a prioridade de identificação de `Hexa acelular` antes de `HB`.
- **`RoboGoData_PlanilhaAntiga/conferir_avaliacoes_godata.py`:** conferência limitada exclusivamente a casos em branco ou `AGUARDANDO ANÁLISE` (evitando sobrescrever ajustes manuais em casos já avaliados), suporte dinâmico a todos os slots `VACINA 1..N` na aba `acompanhamento`, opção `--reprocessar-paciente` e regra de `Negada` restrita às vacinas da coluna K (`Imunobiológicos solicitados`).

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
