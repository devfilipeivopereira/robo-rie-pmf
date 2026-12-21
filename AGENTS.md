# AGENTS.md — Guia para Continuidade por IA ou Desenvolvedores

Este arquivo concentra o contexto técnico essencial para que qualquer desenvolvedor ou assistente de IA consiga assumir a manutenção e evolução dos projetos do repositório **`robo-rie-pmf`** com segurança e precisão.

---

## 1. Idioma e Comunicação
- Toda documentação, interface gráfica, logs para a equipe e comunicação com os operadores devem estar em **português do Brasil (`pt-BR`)**, em linguagem clara e acessível.

## 2. Estrutura do Repositório

```text
robo-rie-pmf/
├── README.md                              # Visão geral do ecossistema
├── AGENTS.md                              # Este guia de continuidade
├── CONTRIBUTING.md                        # Regras de contribuição e segurança
├── .gitignore                             # Proteção global contra vazamento de segredos/dados
├── docs/
│   ├── ARQUITETURA_E_CONTINUIDADE.md      # Arquitetura detalhada e roadmap
│   └── tabela_de_mapeamento.xlsx          # Mapeamento dos campos do formulário Go.Data
├── RoboGoData_PlanilhaAntiga/             # Suite RIE 2026 (4 etapas + Painel GUI Tkinter)
│   ├── painel_crie.py                     # Interface gráfica principal em 4 etapas
│   ├── triagem_planilha.py                # Etapa 1: Triagem clínica, anexos/OCR e codificação incremental
│   ├── teste_pessoal.py                   # Etapa 2: Digitação de aprovados no Go.Data (Playwright)
│   ├── conferir_avaliacoes_godata.py      # Etapa 3: Leitura de avaliações via API Go.Data -> CODIFICADO + acompanhamento
│   ├── atualizar_planilha_oficial_2026.py # Etapa 4: Sincronização com planilha oficial 2026
│   ├── env_loader.py                      # Carregador leve de variáveis .env (stdlib)
│   ├── godata_listas_cache.json           # Cache público de salas de vacina, 68 indicações e vacinas do Go.Data
│   ├── Documentos_Instrucao_RIE/          # Guias oficiais (Word/PDF) e Notas Técnicas
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
├── RoboGoData/                            # Automação Go.Data voltada para a planilha nova (RIE 2027)
│   ├── teste_pessoal.py                   # Robô principal de digitação (Playwright + Drive)
│   ├── env_loader.py                      # Carregador leve de variáveis .env
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
├── RoboTirarnotaRIE/                      # App desktop Windows (CustomTkinter) — Etapa Final SIES + E-mail
│   ├── main.py                            # Ponto de entrada
│   ├── src/                               # Módulos desacoplados (UI, SIES bot, Sheets, E-mail, D2, Config, Histórico)
│   ├── tests/test_core.py                 # Testes unitários das regras de negócio
│   ├── data/sies_catalogo.json            # Catálogo de unidades solicitantes e insumos do SIES
│   ├── docs/sies_fluxo.md                 # Mapeamento completo das telas/endpoints ASP do SIES
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
└── RoboEvolucaoCelk/                      # Projeto futuro: automação de evolução no Celk Saúde
    ├── .env.example
    └── README.md
```

---

## 3. Regras de Segurança Obrigatórias (Repositório Público)
1. **NUNCA** inserir senhas, e-mails pessoais/internos, tokens, API keys, IDs reais de planilhas Google ou caminhos de rede interna (`\\172...`, `Z:\...`) diretamente no código-fonte.
2. Todas as credenciais e identificadores devem ser lidos de:
   - Variáveis de ambiente / arquivo `.env` local (usando `env_loader.carregar_env()`), ou
   - Arquivos de configuração locais listados no `.gitignore` (`credenciais.json`, `config_painel.json`, `config/settings.json`).
3. **NUNCA** versionar dados de pacientes: logs (`logs/`, `ultimo_log.txt`), anexos (`anexos_temp/`), prints (`erro_*.png`), auditorias (`auditoria_anexos.json`), PDFs de notas (`notas_pdf/`) ou nomes reais em testes unitários.

---

## 4. Regras de Negócio Críticas a Preservar

### 4.1 `RoboGoData_PlanilhaAntiga` (Triagem e Fluxo CRIE 2026)
- **Separação de responsabilidades:** `triagem_planilha.py` e `conferir_avaliacoes_godata.py` operam **estritamente em modo SOMENTE LEITURA** no Go.Data. Apenas `teste_pessoal.py` cria registros no Go.Data, e apenas para casos aprovados (`OK` na 1ª triagem ou `ok`/`ok código N` na coluna `SEGUNDA TRIAGEM`).
- **Modo incremental:** `triagem_planilha.py` nunca limpa nem sobrescreve linhas já marcadas com `Codificado` na coluna `STATUS TRIAGEM` da aba `ORIGINAL`. Apenas linhas novas são anexadas ao final da `CODIFICADO`.
- **Regras clínicas principais da triagem:**
  - **Médico/CRM:** parcialmente ilegível/cortado pode passar (`OK`); bloqueia apenas se `AUSENTE`.
  - **Enfermeiro (COREN):** permitido **somente** para **Usuário de PrEP (categoria 60)** (inclusive apenas com receita/formulário do medicamento); bloqueado para TARV (HIV) e todas as demais indicações.
  - **Anexos invertidos (caderneta ↔ prescrição):** passam e têm links reorganizados automaticamente na aba `CODIFICADO`.
  - **Hepatite A:** não exige exame anti-HAV.
  - **Pneumocócica 20 (`VPC20`):** barrar se a caderneta tiver `>= 2` doses de Pneumo 23 (`VPP23`); barrar se idade `>= 85` anos solicitando **apenas** VPC20.
  - **Asma (`CID J45`):** só codificar na categoria `(3)` se constar explicitamente `moderada` ou `grave`.
  - **Categoria `(59)` (crianças 5–11 anos — COVID-19):** aceita caderneta + prescrição OU duas cadernetas de vacina.
  - **HIV + MPOX:** manter na categoria `(2)` (não usar categoria `(68)` neste momento).
  - **Duplicatas:** comparar `Nome + Nome da mãe` ou `Nome + Data de nascimento` apenas contra pedidos **ativos** (`AGUARDANDO ANÁLISE`, `Aprazado` ou sem classificação); pedidos anteriores `Pendente de informações`, `Negado` ou `Duplicado/mesclado` passam livremente para permitir redigitação.

### 4.2 `RoboTirarnotaRIE` (Emissão SIES + D2 + E-mail)
- Processa pacientes com `EVOLUÍDO = TRUE`, status preenchido e `Nº da NOTA` vazio, agrupados por Centro de Saúde.
- Soma automaticamente doses `D2` importadas do Celk Saúde (`.xlsx` ou `.csv`) às vacinas `Autorizada` que exigem nota no SIES (`Hep A`, `HIB`, `Hexa`, `Mpox`, `Covid`, configuráveis).
- Quando nenhuma vacina do CS exige nota no SIES, pula o SIES, envia e-mail sem número de nota e grava `X` na planilha.
- **SIES (boletonfm.asp):** nunca clicar no botão *Visualizar* dentro de `sucesso_nfm.asp` (causa erro `ORA-00936`); abrir sempre `mostra_nfm.asp?cd_nfm={cd_nfm}` e então abrir `boletonfm.asp`.

---

## 5. Comandos de Validação Obrigatórios Antes de Qualquer Commit

```powershell
# 1. Validar sintaxe de TODOS os arquivos Python do repositório
python -m compileall -q RoboGoData_PlanilhaAntiga RoboGoData RoboTirarnotaRIE

# 2. Rodar testes unitários do RoboTirarnotaRIE
python -m unittest discover -s RoboTirarnotaRIE/tests -v

# 3. Testar triagem em modo simulação (requer .env e credenciais.json locais)
python RoboGoData_PlanilhaAntiga/triagem_planilha.py --dry-run
```
