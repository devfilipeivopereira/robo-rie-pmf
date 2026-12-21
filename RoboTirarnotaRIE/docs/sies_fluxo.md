# Fluxo Técnico Completo do SIES — RoboTirarnotaRIE

Mapeado ao vivo em `http://sies.saude.gov.br` (Entidade: `12277` — `SECRETARIA MUNICIPAL DE SAUDE DE FLORIANOPOLIS/SC`, Área: `1` / `IMUNOBIOLOGICO`).

## 1. Login (`http://sies.saude.gov.br/senha.asp`)
- **Form:** `form[name="auth"]` (`POST /senha.asp`)
- **Usuário:** `input[name="tx_loginname"]`
- **Senha:** `input[name="tx_senha"]`
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`
- **Popup de aviso:** fecha/ignora automaticamente a aba `transferencia.asp` se abrir.
- **Timeouts:** configurar timeouts generosos (60–90s) pois o SIES frequentemente demora 15–30s para responder.

## 2. Pedido Externo — Seleção do CS e Vacinas (`http://sies.saude.gov.br/seleciona_material_externo.asp`)
- **Form:** `form#frMaterialPedido`
- **Solicitante (CS):** `select#cd_entidade_destino` (`onchange="submit()"` — recarrega a página ao mudar!)
  - Lista completa dos 82 códigos/nomes em `data/sies_catalogo.json`.
- **Insumos:** tabela `RELAÇÃO DE INSUMOS` com colunas `OK | Insumo | Unidade`.
  - Marcar o `input[type="checkbox"][name="cd_insumo_unidade"]` na linha (`<tr>`) que corresponda exatamente ao `Insumo` + `Unidade` configurados.
  - Mapeamento padrão inicial (editável no app):
    - Hepatite A (`Hep A`) → `VACINA HEPATITE A ADULTO - 01 DOSE` (`FRASCO`)
    - Hexavalente (`Hexa`) → `VACINA HEXA ACELULAR (DTPA/HB/VIP/HIB) - 01 DOSE` (`SERINGA`)
    - HIB (`HIB`) → `VACINA HIB - 01 DOSE` (`FRASCO`) *(o SIES inclui o diluente automaticamente)*
    - Mpox (`Mpox`) → `VACINA VARÍOLA SÍMIA (ATENUADA) - 01 DOSE 0,5 ML` (`FRASCO`)
    - Covid → configurável na tabela do app.
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`

## 3. Quantificação do Pedido (`http://sies.saude.gov.br/inclui_pedido_externo.asp`)
- **Form:** `form[name="frincluipedido"]` (`POST conf_pedido.asp`)
- **Justificativa do Pedido:** `select[name="cd_tipo_nota"]` → sempre `"27"` (`ROTINA`).
- **Observação:** `textarea[name="tx_obs_pedido"]` (vazio por padrão).
- **Itens:** sempre em **doses** (`input[name="nu_qtd_solicitada1"]`, `nu_qtd_solicitada2`, ...), respeitando múltiplos (`onblur="multiplo(this, N)"`).
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`

## 4. Confirmação do Pedido (`http://sies.saude.gov.br/conf_pedido.asp`)
- **Form:** `form[name="frConfPedido"]`
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`

## 5. Sucesso do Pedido (`http://sies.saude.gov.br/sucesso_pedido.asp`)
- Capturar **`Número do Pedido`** (`cd_pedido`) e **`Data do Pedido`** (`dt_pedido`, ex.: `09/12/2026 17:43:46`).

## 6. 1ª Autorização — Área Técnica (`autoriza_pedido_at.asp`)
- **Atalho direto por URL:**
  `http://sies.saude.gov.br/autoriza_pedido_at.asp?cd_pedido={cd_pedido}&dt_pedido={dt_pedido}&cd_situacao=2&cd_entidade_origem=12277&cd_entidade_destino={cd_entidade_destino}`
- **Validação de segurança:** verificar se algum `input[name="nu_qtd_atendidaN"]` ou `input[name="lo_liberadoN"]` está `disabled` (indica estoque insuficiente/zerado no SIES → pausar e alertar!).
- **Marcar todos:** `input[name="lo_liberado_todo"]` (preenche automaticamente `nu_qtd_atendidaN` com a quantidade solicitada).
- **Botão Ok:** `input#botaoOKAguarde`
- **Sucesso:** `sucesso_autoriza_pedido_at.asp` (`PEDIDO AUTORIZADO COM SUCESSO`).

## 7. 2ª Autorização — Coordenação da Área Técnica (`autoriza_pedido_coord.asp`)
- **Atalho direto por URL:**
  `http://sies.saude.gov.br/autoriza_pedido_coord.asp?cd_pedido={cd_pedido}&dt_pedido={dt_pedido}&cd_entidade_origem=12277&cd_entidade_destino={cd_entidade_destino}`
- **Marcar todos:** `input[name="lo_liberado_todo"]`
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`
- **Sucesso:** `sucesso_autoriza_pedido_coord.asp` (`PEDIDO AUTORIZADO COM SUCESSO`).

## 8. Elaboração da NFM (`cad_nfm.asp`)
- **Atalho direto por URL** (ou via `pesquisa_nfm.asp` → `#image1` Área Atual):
  `http://sies.saude.gov.br/cad_nfm.asp?cd_pedido={cd_pedido}&dt_pedido={dt_pedido}&cd_entidade_origem=12277&cd_entidade_destino={cd_entidade_destino}&cd_situacao=16&altera=1`
- **Tipo de Movimento:** `select[name="cd_tipo_nota"]` → `"13"` (`DISTRIBUIÇÃO A SETORES CONSUMIDORES`)
- **Tipo de Transporte:** `select[name="cd_tipo_transporte"]` → `"2"` (`TERRESTRE`)
- **Observação do fornecimento:** `textarea[name="tx_obs_nfm"]` → `"Nomes dos pacientes enviados por e-mail."` (editável antes de emitir)
- **Marcar todos:** `input[name="lo_liberado_todo"]` (preenche `nu_qtd_enviadaN` automaticamente)
- **Botão Ok:** `input[type="image"][src*="botao_ok.jpg"]`

## 9. Confirmação da NFM e Lotes (`conf_nfm.asp`)
- O SIES já seleciona automaticamente o lote com validade mais próxima (FEFO).
- *(Opcional: `escolher lotes` via `alteralote(...)` se o operador quiser revisar manualmente no modo assistido.)*
- **Botão Ok:** `input#botaoOKAguarde` (`onclick="return verifica()"`)

## 10. Sucesso da NFM (`sucesso_nfm.asp`) e Impressão Limpa (`mostra_nfm.asp` → `boletonfm.asp`)
- Em `sucesso_nfm.asp` (`NOTA DE FORNECIMENTO GRAVADA COM SUCESSO`), capturar o **`Número da NFM`** (`cd_nfm`).
- **Não** usar o botão *Visualizar* de `sucesso_nfm.asp` (dá erro `ORA-00936` em `boletonfm.asp` via POST).
- **Abrir direto:** `http://sies.saude.gov.br/mostra_nfm.asp?cd_nfm={cd_nfm}` → clicar em **Visualizar** (`abrejanela('boletonfm.asp?cd_nfm=...&pesquisa=1', ...)`).
- Capturar a página do boleto `boletonfm.asp?...` (HTML limpo), salvar em PDF e enviar para a impressora configurada!
