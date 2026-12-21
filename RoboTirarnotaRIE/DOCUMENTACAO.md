# Documentação Técnica (`DOCUMENTACAO.md`) — `RoboTirarnotaRIE`

## 1. Arquitetura Modular (`src/`)

| Módulo | Responsabilidade |
| :--- | :--- |
| `main.py` | Ponto de entrada da aplicação CustomTkinter |
| `src/app_ui.py` | Interface gráfica desktop (abas de operação, prévia de e-mail, CSs/E-mails, De/Para de Vacinas, histórico e configurações/testes) |
| `src/sheets_service.py` | Leitura da planilha Google (`EVOLUÍDO = TRUE`, status preenchido, `Nº da NOTA` vazio) e atualização em lote (`Autorizada` → `Dose enviada`, gravação de nº da nota ou `X`) |
| `src/d2_loader.py` | Importação de relatórios de doses `D2` exportados do Celk Saúde (`.xlsx` via `openpyxl` ou `.csv`) |
| `src/batch_planner.py` | Agrupamento por Centro de Saúde, soma de doses (planilha + D2) e decisão automática entre emissão de nota no SIES ou fluxo sem nota (`X`) |
| `src/sies_bot.py` | Automação Playwright no SIES (login, pedido externo, 1ª autorização AT, 2ª autorização Coordenação, NFM FEFO, captura de `cd_nfm`, abertura limpa de `mostra_nfm.asp` → `boletonfm.asp`, PDF e impressão) |
| `src/email_service.py` | Montagem do e-mail HTML padronizado (incluindo tabela `D2:` e destaque vermelho claro para `Negada`) e envio SMTP (STARTTLS porta 587) |
| `src/config_manager.py` | Leitura/gravação de `config/settings.json` (ignorado pelo Git) e carregamento de `data/sies_catalogo.json` |
| `src/history_store.py` | Registro local do histórico de lotes processados |
| `src/models.py` | Modelos tipados (`dataclasses`) para pacientes, vacinas, D2, CSs e planos de lote |

## 2. Regras Técnicas Críticas do SIES
- Detalhamento completo em [`docs/sies_fluxo.md`](./docs/sies_fluxo.md).
- **Entidade padrão:** `12277` (SMS Florianópolis), Justificativa `27` (`ROTINA`), Movimento `13` (`DISTRIBUIÇÃO A SETORES CONSUMIDORES`), Transporte `2` (`TERRESTRE`).
- **Erro conhecido do SIES (`ORA-00936`):** nunca usar o botão *Visualizar* dentro de `sucesso_nfm.asp`; sempre abrir `mostra_nfm.asp?cd_nfm={cd_nfm}` e só então abrir `boletonfm.asp`.

## 3. Testes Automatizados
- Suíte em `tests/test_core.py` (4 testes cobrindo parser da planilha, planejamento SIES + D2, fluxo `X`, geração de HTML de e-mail, importação CSV de D2 e parsers de telas do SIES).
- Comando: `python -m unittest discover -s tests -v`
