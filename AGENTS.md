# AGENTS.md — Regra Permanente de Trabalho e Guia de Continuidade (`robo-rie-pmf`)

Este arquivo define a **regra permanente de trabalho** e o contexto técnico obrigatório para qualquer pessoa desenvolvedora ou inteligência artificial que atuar nos projetos do repositório **`https://github.com/devfilipeivopereira/robo-rie-pmf`**.

---

## 1. Regra Permanente de Trabalho (Execução Automática Obrigatória)

Sempre que concluir uma alteração, correção, melhoria ou nova funcionalidade em qualquer projeto deste repositório, execute **automaticamente** as 10 etapas abaixo (sem interromper o desenvolvimento para pedir confirmações desnecessárias):

1. **Testar e validar:** verifique se as alterações estão funcionando corretamente, executando `python -m compileall -q` e todos os testes disponíveis (`python -m unittest discover -s RoboTirarnotaRIE/tests -v`, `--dry-run`, etc.). Sempre que alterar `painel_crie.py`, `triagem_planilha.py`, `teste_pessoal.py`, `conferir_avaliacoes_godata.py` ou `atualizar_planilha_oficial_2026.py` em `RoboGoData_PlanilhaAntiga`, execute automaticamente `gerar_exe.bat` no ambiente de produção para atualizar o `PainelCRIE_GoData.exe` (mantendo o `.exe` fora do Git) e valide `--worker contadores`, garantindo que todos os atalhos da Área de Trabalho da equipe abram sempre a versão atualizada.
2. **Atualizar toda a documentação afetada (em português do Brasil — `pt-BR`):**
   - `README.md` — apresentação e funcionamento do projeto.
   - `CHANGELOG.md` — histórico das alterações, com datas (`AAAA-MM-DD`).
   - `DOCUMENTACAO.md` — documentação técnica.
   - `INSTALACAO.md` — instalação, dependências e configurações.
   - `PROGRESSO.md` — estado atual, pendências e próximos passos.
3. **Registrar continuidade no `PROGRESSO.md`:** inclua informações claras e suficientes para que outra inteligência artificial ou desenvolvedor consiga continuar o trabalho exatamente de onde paramos.
4. **Verificar atualizações no GitHub antes de enviar:** execute `git fetch origin` e `git pull --rebase origin main` (ou merge limpo), preservando integralmente o trabalho de outros colaboradores.
5. **Versionar e enviar automaticamente:** execute `git add` apenas dos arquivos pertinentes, `git commit` com mensagem clara, descritiva e em português, e `git push origin main`.
6. **Segurança e privacidade rigorosas (repositório público):** **NUNCA** envie senhas, tokens, credenciais, arquivos `.env`, `credenciais.json`, `service_account.json`, `config_painel.json`, `config/settings.json`, IDs reais de planilhas Google, e-mails pessoais/internos, dados pessoais de pacientes, logs (`logs/`, `ultimo_log.txt`), anexos (`anexos_temp/`), prints (`erro_*.png`), auditorias (`auditoria_anexos.json`), PDFs de notas (`notas_pdf/`) ou executáveis (`.exe`). Respeite sempre as autorizações de compartilhamento do ambiente de trabalho.
7. **Preservação do histórico:** **NUNCA** utilize `git push --force` / `--force-with-lease`, nunca apague históricos e nunca sobrescreva alterações de terceiros.
8. **Confirmar sincronização:** verifique se o envio foi concluído com sucesso e se o GitHub está atualizado com o último commit.
9. **Resolução de erros:** caso ocorra algum erro, tente resolvê-lo automaticamente. Se precisar de intervenção do usuário, explique passo a passo em linguagem simples e sem termos técnicos desnecessários.
10. **Resumo final padronizado:** ao concluir cada tarefa, apresente o resumo abaixo, marcando como concluídas (`✅`) **somente** as etapas realmente executadas com sucesso:

```markdown
✅ Alterações realizadas
✅ Testes executados
✅ Documentação atualizada
✅ Commit realizado
✅ Push realizado
✅ GitHub sincronizado
🔗 Link do último commit
```

---

## 2. Idioma e Comunicação
- Toda comunicação com o usuário, documentação, mensagens de commit e interfaces devem estar em **português do Brasil (`pt-BR`)**, em linguagem clara e acessível.

---

## 3. Estrutura do Repositório

```text
robo-rie-pmf/
├── README.md                              # Apresentação geral do ecossistema
├── CHANGELOG.md                           # Histórico geral de alterações com datas
├── DOCUMENTACAO.md                        # Documentação técnica consolidada
├── INSTALACAO.md                          # Guia geral de instalação e configuração
├── PROGRESSO.md                           # Estado atual, pendências e continuidade
├── AGENTS.md                              # Regra permanente e guia para IA/desenvolvedores
├── CONTRIBUTING.md                        # Guia de contribuição e checklist de segurança
├── .agents/rules/robo-rie-pmf.md          # Regra nativa persistente do Antigravity
├── .gitignore                             # Proteção global contra vazamento de segredos/dados
├── docs/
│   ├── ARQUITETURA_E_CONTINUIDADE.md      # Arquitetura detalhada e roadmap
│   └── tabela_de_mapeamento.xlsx          # Mapeamento dos campos do formulário Go.Data
├── RoboGoData_PlanilhaAntiga/             # Suite RIE 2026 (4 etapas + Painel GUI Tkinter)
├── RoboGoData/                            # Automação Go.Data — Planilha Nova (RIE 2027)
├── RoboTirarnotaRIE/                      # App desktop Windows — Etapa Final SIES + D2 + E-mail
└── RoboEvolucaoCelk/                      # Projeto futuro — Evolução no Celk Saúde
```

Cada pasta de projeto também mantém seu conjunto próprio de `README.md`, `CHANGELOG.md`, `DOCUMENTACAO.md`, `INSTALACAO.md`, `PROGRESSO.md` e `.env.example`.

---

## 4. Regras de Negócio Críticas a Preservar

### 4.1 `RoboGoData_PlanilhaAntiga` (Triagem e Fluxo CRIE 2026)
- **Separação de responsabilidades:** `triagem_planilha.py` e `conferir_avaliacoes_godata.py` operam **estritamente em modo SOMENTE LEITURA** no Go.Data. Apenas `teste_pessoal.py` cria registros no Go.Data, e apenas para casos aprovados (`OK` na 1ª triagem ou `ok`/`ok código N` na coluna `SEGUNDA TRIAGEM`).
- **Modo incremental:** `triagem_planilha.py` nunca limpa nem sobrescreve linhas já marcadas com `Codificado` na coluna `STATUS TRIAGEM` da aba `ORIGINAL`. Apenas linhas novas são anexadas ao final da `CODIFICADO`.
- **Regras clínicas principais da triagem:**
  - **Médico/CRM:** parcialmente ilegível/cortado pode passar (`OK`); bloqueia apenas se `AUSENTE`.
  - **Enfermeiro (COREN):** permitido **somente** para **Usuário de PrEP (categoria 60)** (inclusive apenas com receita/formulário do medicamento); bloqueado para TARV (HIV) e todas as demais indicações.
  - **Vacina solicitada obrigatória na prescrição médica:** toda vacina solicitada deve constar descrita na prescrição médica (bloqueia se ausente ou prescrição ilegível ao OCR); exceções únicas: PrEP (cat. `60`) e COVID 5–11 anos (cat. `59`) com duas cadernetas.
  - **RN prematuro (Hexa acelular):** exige descrição explícita de **idade gestacional (IG) e peso ao nascimento** na prescrição médica, atendendo a **`< 33 semanas` (até 32 semanas e 6 dias)** ou **`< 1500 gramas`** ao nascimento.
  - **Conferência no Go.Data (`conferir_avaliacoes_godata.py`):** consultar e atualizar **apenas** casos com `CLASSIFICAÇÃO GO.DATA` vazia ou `AGUARDANDO ANÁLISE` (nunca sobrescrever casos já classificados/editados manualmente); mapear dinamicamente todos os blocos `VACINA 1..N` na aba `acompanhamento`; incluir como `Negada` **apenas** vacinas da coluna K (`Imunobiológicos solicitados`), sem incluir vacinas extras que constem somente na prescrição médica.
  - **Anexos invertidos (caderneta ↔ prescrição):** passam e têm links reorganizados automaticamente na aba `CODIFICADO`.
  - **Hepatite A:** não exige exame anti-HAV.
  - **Pneumocócica 20 (`VPC20`):** barrar se a caderneta tiver `>= 2` doses de Pneumo 23 (`VPP23`); barrar se idade `>= 85` anos solicitando **apenas** VPC20.
  - **Asma (`CID J45`):** só codificar na categoria `(3)` se constar explicitamente `moderada` ou `grave`.
  - **Categoria `(59)` (crianças 5–11 anos — COVID-19):** aceita caderneta + prescrição OU duas cadernetas de vacina.
  - **HIV + MPOX:** manter na categoria `(2)` (não usar categoria `(68)` neste momento).
  - **Vacinas omitidas na codificação:** não listar `Vacina hepatite B recombinante (HB)` nem `Vacina sarampo, caxumba e rubéola (tríplice viral)` na coluna `Imunobiológicos solicitados` ao codificar.
  - **Duplicatas:** comparar `Nome + Nome da mãe` ou `Nome + Data de nascimento` apenas contra pedidos **ativos** (`AGUARDANDO ANÁLISE`, `Aprazado` ou sem classificação); pedidos anteriores `Pendente de informações`, `Negado` ou `Duplicado/mesclado` passam livremente para permitir redigitação.

### 4.2 `RoboTirarnotaRIE` (Emissão SIES + D2 + E-mail)
- Processa pacientes com `EVOLUÍDO = TRUE`, status preenchido e `Nº da NOTA` vazio, agrupados por Centro de Saúde.
- Soma automaticamente doses `D2` importadas do Celk Saúde (`.xlsx` ou `.csv`) às vacinas `Autorizada` que exigem nota no SIES (`Hep A`, `HIB`, `Hexa`, `Mpox`, `Covid`, configuráveis).
- Quando nenhuma vacina do CS exige nota no SIES, pula o SIES, envia e-mail sem número de nota e grava `X` na planilha.
- **SIES (`boletonfm.asp`):** nunca clicar no botão *Visualizar* dentro de `sucesso_nfm.asp` (causa erro `ORA-00936`); abrir sempre `mostra_nfm.asp?cd_nfm={cd_nfm}` e então abrir `boletonfm.asp`.

---

## 5. Comandos Padrão de Validação

```powershell
# 1. Validar sintaxe de TODOS os arquivos Python do repositório
python -m compileall -q RoboGoData_PlanilhaAntiga RoboGoData RoboTirarnotaRIE

# 2. Rodar testes unitários do RoboTirarnotaRIE
python -m unittest discover -s RoboTirarnotaRIE/tests -v

# 3. Simular triagem (quando houver .env e credenciais.json locais)
python RoboGoData_PlanilhaAntiga/triagem_planilha.py --dry-run
```
