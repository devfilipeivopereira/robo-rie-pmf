# Guia de Contribuição (`CONTRIBUTING.md`)

Obrigado pelo interesse em manter ou evoluir os projetos de automação do fluxo RIE / CRIE!

## Antes de Alterar Qualquer Código

1. Leia o [`README.md`](./README.md) da raiz e o `README.md` do projeto específico que você vai modificar.
2. Leia o [`AGENTS.md`](./AGENTS.md) para conhecer as regras de negócio clínicas e operacionais que não podem ser quebradas.
3. Crie um ambiente virtual Python isolado (`.venv`) dentro da pasta do projeto em que estiver trabalhando.

## Padrões de Segurança (Obrigatório)

Este é um repositório **público**. Antes de fazer qualquer `git commit`:

- [ ] Nenhum arquivo `.env`, `credenciais.json`, `service_account.json`, `config_painel.json` ou `config/settings.json` está sendo versionado.
- [ ] Nenhuma senha, token, e-mail real de operador ou ID real de planilha Google foi escrita diretamente no código.
- [ ] Nenhum log (`logs/`, `ultimo_log.txt`), anexo de paciente (`anexos_temp/`), captura de tela (`erro_*.png`) ou PDF gerado (`notas_pdf/`) está incluído no commit.
- [ ] Todos os nomes utilizados em testes automatizados (`tests/`) são estritamente fictícios.

## Checklist de Qualidade

1. Valide a sintaxe de todos os scripts Python alterados:
   ```powershell
   python -m py_compile caminho/do/arquivo.py
   ```
2. Execute a suíte de testes unitários do `RoboTirarnotaRIE`:
   ```powershell
   python -m unittest discover -s RoboTirarnotaRIE/tests -v
   ```
3. Sempre teste alterações nos scripts de planilha usando `--dry-run` antes de gravar dados reais.
4. Atualize a documentação (`README.md` e `AGENTS.md`) sempre que uma nova regra de triagem, coluna de planilha ou etapa de automação for adicionada.
