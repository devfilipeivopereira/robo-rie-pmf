# Ecossistema de Automação RIE / CRIE — SMS Florianópolis (`robo-rie-pmf`)

Este repositório reúne os projetos de automação desenvolvidos em **Python** para agilizar, padronizar e auditar o fluxo de **Requisição de Imunobiológicos Especiais (RIE / CRIE)** da Gerência de Vigilância Epidemiológica / Imunização da Secretaria Municipal de Saúde de Florianópolis (PMF).

> **Aviso de Privacidade e Segurança:** Este repositório contém **apenas código-fonte, listas técnicas de referência e manuais de instrução**. Nenhuma senha, credencial, token, ID de planilha interna ou dado pessoal de pacientes é armazenado aqui. Todas as credenciais e identificadores devem ser configurados localmente via arquivos `.env` e arquivos JSON de conta de serviço (ignorados pelo `.gitignore`).

---

## Visão Geral dos Projetos

| Pasta | Projeto | Papel no Fluxo RIE | Estado Atual |
| :--- | :--- | :--- | :--- |
| [`RoboGoData_PlanilhaAntiga/`](./RoboGoData_PlanilhaAntiga/README.md) | **Suite RIE 2026 — Painel CRIE & Triagem** | Fluxo completo da planilha 2026: 1) Triagem + OCR de anexos + Codificação (`ORIGINAL` → `CODIFICADO`); 2) Digitação de aprovados no Go.Data; 3) Conferência de avaliações do Go.Data (`CODIFICADO` + `acompanhamento`); 4) Atualização da Planilha Oficial 2026. Inclui interface gráfica desktop (`painel_crie.py`). | **Em produção / ativo** |
| [`RoboGoData/`](./RoboGoData/README.md) | **Automação Go.Data — Planilha Nova (RIE 2027)** | Robô dedicado à digitação automatizada de solicitações no Go.Data a partir da nova estrutura de planilha (`RIE 2027`), com download de anexos do Google Drive e re-login automático. | **Funcional / validado em lote de testes** |
| [`RoboTirarnotaRIE/`](./RoboTirarnotaRIE/README.md) | **Emissão de Notas SIES, D2 e E-mails aos CSs** | Aplicativo desktop Windows (CustomTkinter + Playwright) para a etapa final: lê casos evoluídos da planilha, soma doses `D2` do Celk Saúde, emite Nota de Fornecimento (NFM) no SIES, salva/imprime o boleto em PDF, envia e-mail HTML padronizado ao Centro de Saúde e atualiza a planilha em lote. | **Implementado com testes unitários / pronto para configuração de produção** |
| [`RoboEvolucaoCelk/`](./RoboEvolucaoCelk/README.md) | **Automação de Evolução no Celk Saúde** | Projeto planejado para automatizar o registro de evoluções/liberações nos prontuários dos pacientes no sistema Celk Saúde (ponte entre a autorização do CRIE e a etapa de envio de notas). | **Em planejamento (pasta reservada)** |
| [`docs/`](./docs/) | **Documentação Técnica Compartilhada** | Contém a [`tabela_de_mapeamento.xlsx`](./docs/tabela_de_mapeamento.xlsx) (mapeamento de campos do formulário Go.Data) e o guia [`ARQUITETURA_E_CONTINUIDADE.md`](./docs/ARQUITETURA_E_CONTINUIDADE.md). | **Atualizado** |

---

## Fluxo Ponta a Ponta (Arquitetura Geral)

```mermaid
flowchart LR
    A["Formulário / Planilha Google<br/>(ORIGINAL)"] --> B["RoboGoData_PlanilhaAntiga<br/>Etapa 1: Triagem + OCR + Codificação"]
    B --> C["RoboGoData_PlanilhaAntiga / RoboGoData<br/>Etapa 2: Digitação no Go.Data"]
    C --> D["Avaliação pela Regional / CRIE<br/>no Go.Data"]
    D --> E["RoboGoData_PlanilhaAntiga<br/>Etapa 3: Conferência de Avaliações<br/>(CODIFICADO + acompanhamento)"]
    E --> F["RoboGoData_PlanilhaAntiga<br/>Etapa 4: Planilha Oficial 2026"]
    E --> G["RoboEvolucaoCelk (Futuro)<br/>Evolução no Prontuário Celk"]
    G --> H["RoboTirarnotaRIE<br/>Nota SIES + D2 + E-mail CS + Baixa"]
```

---

## Pré-requisitos Gerais (Para Executar em Outro Computador)

1. **Sistema Operacional:** Windows 10 ou Windows 11 (recomendado, pois a triagem utiliza OCR nativo offline do Windows e o `RoboTirarnotaRIE` suporta impressão local no Windows).
2. **Python 3.11 ou superior** instalado com a opção **"Add python.exe to PATH"** marcada.
3. **Navegador Chromium / Edge / Chrome** (gerenciado automaticamente pelo `playwright install chromium` ou com fallback para Edge/Chrome do sistema).
4. **Credenciais locais (não incluídas no repositório):**
   - Arquivo JSON de **Conta de Serviço do Google Cloud** com acesso às APIs **Google Sheets** e **Google Drive**, compartilhado como *Editor* nas planilhas correspondentes.
   - Usuário e senha do **Go.Data** (para os projetos `RoboGoData_PlanilhaAntiga` e `RoboGoData`).
   - Usuário e senha do **SIES** + Senha de App SMTP do Gmail/Google Workspace (para o `RoboTirarnotaRIE`).

Consulte o `README.md` dentro da pasta de cada projeto para o passo a passo completo de instalação, `.env` e execução.

---

## Documentação Padronizada do Repositório

Todos os projetos seguem a mesma estrutura de documentação em português (mantida atualizada a cada alteração):

- [`README.md`](./README.md) — Apresentação geral e funcionamento do ecossistema.
- [`CHANGELOG.md`](./CHANGELOG.md) — Histórico cronológico de alterações com datas.
- [`DOCUMENTACAO.md`](./DOCUMENTACAO.md) — Documentação técnica, integrações e segurança.
- [`INSTALACAO.md`](./INSTALACAO.md) — Instalação, dependências e configuração em outro computador.
- [`PROGRESSO.md`](./PROGRESSO.md) — Estado atual, pendências e próximos passos para continuidade.
- [`AGENTS.md`](./AGENTS.md) — Regra permanente de trabalho e guia para IA/desenvolvedores.
- [`CONTRIBUTING.md`](./CONTRIBUTING.md) — Padrões de contribuição, testes e boas práticas.
- [`docs/ARQUITETURA_E_CONTINUIDADE.md`](./docs/ARQUITETURA_E_CONTINUIDADE.md) — Arquitetura detalhada e roadmap técnico.
