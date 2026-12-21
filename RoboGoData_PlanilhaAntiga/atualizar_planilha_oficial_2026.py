"""
Atualizar Planilha Oficial 2026 (CODIFICADO -> RIE - 2026 oficial)
==================================================================
Repassa automaticamente os resultados da aba CODIFICADO (planilha de trabalho
'RIE 2026 PARA DIGITAR') para a planilha oficial 'RIE - 2026 (respostas) USAR ESSA':

1. Aba 'Respostas 2026' (a partir da linha 3742 em diante):
   - Coluna 'Inseridos no SIALE':
       * 'Sim' para casos inseridos no Go.Data
       * 'Não' para casos barrados/não inseridos (pendência, 'não' na 2ª triagem ou falha)
       * Mantém em branco casos 'OK' que ainda aguardam digitação no Go.Data
   - Coluna 'OBSERVAÇÃO':
       * Para casos marcados como 'Não', transcreve o texto da coluna
         'RELATÓRIO DE TRIAGEM / PENDÊNCIAS' da aba CODIFICADO.

2. Aba 'Inseridos no SIALE':
   - Apenas para os casos inseridos no Go.Data que ainda não constam nessa aba
     (sem duplicar registros em execuções repetidas):
       * Colunas A–D: Carimbo de data/hora, Nome do paciente, Data de nascimento,
         CS responsável pela solicitação (transcritas da 'Respostas 2026')
       * Coluna E: Data em que foi inserido no Go.Data (DD/MM/AAAA)
       * Coluna F: 'robô'
       * Coluna M: fórmula '=MONTH(A{linha})' (mantendo o padrão da planilha oficial)
   - Atualização da avaliação do Go.Data (tanto em linhas já existentes quanto nas novas,
     preservando verificações manuais feitas por pessoas da equipe):
       * AGUARDANDO ANÁLISE: mantém colunas G–K em branco
       * Aprazado -> Col G = Data da avaliação, Col H = 'Não',
         Col I = 'Atendido' (ou 'Parcialmente' se aprazado parcial), Col J = 'robô'
       * Negado   -> Col G = Data da avaliação, Col H = 'Não', Col I = 'Negado',
         Col J = 'robô', Col K = Observações da avaliação (se houver)
       * Pendente -> Col G = Data da avaliação, Col H = 'Sim', Col I = 'Pendente',
         Col J = 'robô', Col K = Observações da avaliação (se houver)
       * Óbito    -> Col G = Data da avaliação, Col H = 'Não', Col I = 'Negado',
         Col J = 'robô', Col K = 'óbito' (ou Observações da avaliação)

Uso:
  python atualizar_planilha_oficial_2026.py           # Executa a atualização oficial
  python atualizar_planilha_oficial_2026.py --dry-run # Apenas simula sem gravar
"""

import argparse
import os
import re
import unicodedata

import gspread
from gspread.utils import rowcol_to_a1
from google.oauth2.service_account import Credentials

from env_loader import carregar_env

carregar_env()

SPREADSHEET_TRABALHO_ID = os.environ.get("SPREADSHEET_TRABALHO_ID", "").strip()
ABA_CODIFICADO = os.environ.get("ABA_CODIFICADO", "CODIFICADO").strip()

SPREADSHEET_OFICIAL_ID = os.environ.get("SPREADSHEET_OFICIAL_ID", "").strip()
ABA_RESPOSTAS_OFICIAL = os.environ.get("ABA_RESPOSTAS_OFICIAL", "Respostas 2026").strip()
ABA_INSERIDOS_OFICIAL = os.environ.get("ABA_INSERIDOS_OFICIAL", "Inseridos no SIALE").strip()
LINHA_INICIAL_RESPOSTAS = int(os.environ.get("LINHA_INICIAL_RESPOSTAS", "3742"))

ARQUIVO_CREDENCIAIS = os.environ.get("GOOGLE_CREDENTIALS_FILE", "credenciais.json").strip()
NOME_DIGITADOR = os.environ.get("NOME_DIGITADOR", "robô").strip()


def normalizar_texto(texto: object) -> str:
    if not texto:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(ch for ch in sem_acento if not unicodedata.combining(ch))
    return " ".join(sem_acento.lower().split()).strip()


def normalizar_carimbo(texto: object) -> str:
    return " ".join(str(texto or "").split()).strip()


def extrair_somente_data(data_hora_str: str) -> str:
    s = str(data_hora_str or "").strip()
    m = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", s)
    if m:
        return m.group(1)
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m_iso:
        return f"{m_iso.group(3)}/{m_iso.group(2)}/{m_iso.group(1)}"
    return s


def _ultima_linha_nao_vazia(linhas: list[list[str]]) -> int:
    for idx in range(len(linhas), 0, -1):
        if any(str(c).strip() for c in linhas[idx - 1]):
            return idx
    return 0


def _encontrar_coluna(hdr: list[str], nomes_candidatos: list[str]) -> int:
    alvos = {normalizar_texto(n) for n in nomes_candidatos}
    for i, h in enumerate(hdr):
        if normalizar_texto(h) in alvos:
            return i
    raise ValueError(f"Coluna não encontrada no cabeçalho: {nomes_candidatos}")


def _encontrar_coluna_opcional(hdr: list[str], nomes_candidatos: list[str]) -> int | None:
    alvos = {normalizar_texto(n) for n in nomes_candidatos}
    for i, h in enumerate(hdr):
        if normalizar_texto(h) in alvos:
            return i
    return None


def _montar_avaliacao_siale(
    cls_texto: str,
    data_aval: str,
    obs_aval: str,
    conf_vac: str,
) -> tuple[str, str, str, str, str] | None:
    """
    Converte a avaliação do Go.Data (colunas X..AC da CODIFICADO) para as colunas G..K de 'Inseridos no SIALE':
      (Data última visualização, Pendência SIALE, Status da requisição, Verificado por, OBSERVAÇÃO)
    Retorna None para AGUARDANDO ANÁLISE ou casos sem avaliação.
    """
    cls_n = normalizar_texto(cls_texto)
    if not cls_n or "aguardando" in cls_n or "nao localizado" in cls_n:
        return None

    dt = extrair_somente_data(data_aval)
    obs = str(obs_aval or "").strip()
    conf_n = normalizar_texto(conf_vac)

    if cls_n.startswith("aprazado"):
        status = "Parcialmente" if conf_n.startswith("parcial") else "Atendido"
        return (dt, "Não", status, NOME_DIGITADOR, "")
    if cls_n.startswith("negado"):
        return (dt, "Não", "Negado", NOME_DIGITADOR, obs)
    if cls_n.startswith("pendente"):
        return (dt, "Sim", "Pendente", NOME_DIGITADOR, obs)
    if "obito" in cls_n:
        return (dt, "Não", "Negado", NOME_DIGITADOR, obs or "óbito")
    return None


def atualizar_planilha_oficial_2026(
    dry_run: bool = False,
    linha_inicio: int = LINHA_INICIAL_RESPOSTAS,
    linha_fim: int | None = None,
):
    creds = Credentials.from_service_account_file(
        ARQUIVO_CREDENCIAIS,
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    gc = gspread.authorize(creds)

    sh_trab = gc.open_by_key(SPREADSHEET_TRABALHO_ID)
    ws_cod = sh_trab.worksheet(ABA_CODIFICADO)
    cod_rows = ws_cod.get_all_values()
    if len(cod_rows) < 2:
        print("Aba CODIFICADO não possui linhas de dados.")
        return

    sh_of = gc.open_by_key(SPREADSHEET_OFICIAL_ID)
    ws_resp = sh_of.worksheet(ABA_RESPOSTAS_OFICIAL)
    ws_ins = sh_of.worksheet(ABA_INSERIDOS_OFICIAL)

    print("Lendo abas CODIFICADO, Respostas 2026 e Inseridos no SIALE...")
    resp_rows = ws_resp.get_all_values()
    ins_rows = ws_ins.get_all_values()

    # Índices da aba CODIFICADO
    hdr_c = cod_rows[0]
    c_carimbo = 0
    c_nome = _encontrar_coluna(hdr_c, ["Nome do paciente"])
    c_rel = _encontrar_coluna(hdr_c, ["RELATÓRIO DE TRIAGEM / PENDÊNCIAS"])
    c_t2 = _encontrar_coluna(hdr_c, ["SEGUNDA TRIAGEM"])
    c_st = _encontrar_coluna(hdr_c, ["STATUS ROBÔ"])
    c_dh = _encontrar_coluna(hdr_c, ["DATA/HORA GO.DATA"])
    c_cls = _encontrar_coluna_opcional(hdr_c, ["CLASSIFICAÇÃO GO.DATA", "CLASSIFICACAO GO.DATA"])
    c_dt_av = _encontrar_coluna_opcional(hdr_c, ["DATA AVALIAÇÃO", "DATA AVALIACAO"])
    c_obs_av = _encontrar_coluna_opcional(hdr_c, ["OBSERVAÇÕES AVALIAÇÃO", "OBSERVACOES AVALIACAO"])
    c_conf_v = _encontrar_coluna_opcional(hdr_c, ["CONFERÊNCIA VACINAS (APRAZADO)", "CONFERENCIA VACINAS (APRAZADO)"])

    # Índices da aba Respostas 2026
    hdr_r = resp_rows[0]
    r_carimbo = 0
    r_nome = _encontrar_coluna(hdr_r, ["Nome do paciente"])
    r_dn = _encontrar_coluna(hdr_r, ["Data de nascimento"])
    r_cs = _encontrar_coluna(hdr_r, ["CS responsável pela solicitação"])
    r_ins_col = _encontrar_coluna(hdr_r, ["Inseridos no SIALE", "Inseridos no sialie"])
    r_obs_col = _encontrar_coluna(hdr_r, ["OBSERVAÇÃO", "OBSERVACAO"])

    # Indexar CODIFICADO por (carimbo, nome) e por carimbo isolado (para casos com nome corrigido como L128)
    cod_por_carimbo_nome: dict[tuple[str, str], list[tuple[int, list[str]]]] = {}
    cod_por_carimbo: dict[str, list[tuple[int, list[str]]]] = {}
    for nl_c, rc in enumerate(cod_rows[1:], start=2):
        rc_pad = rc + [""] * (len(hdr_c) - len(rc))
        car = normalizar_carimbo(rc_pad[c_carimbo])
        nm = normalizar_texto(rc_pad[c_nome])
        if not car and not nm:
            continue
        cod_por_carimbo_nome.setdefault((car, nm), []).append((nl_c, rc_pad))
        if car:
            cod_por_carimbo.setdefault(car, []).append((nl_c, rc_pad))

    # Indexar registros já existentes na aba 'Inseridos no SIALE' (guardando linha e valores p/ atualizar avaliações)
    ins_existentes: dict[tuple[str, str], tuple[int, list[str]]] = {}
    ins_por_carimbo: dict[str, tuple[int, list[str]]] = {}
    for nl_i, ri in enumerate(ins_rows[1:], start=2):
        if len(ri) >= 2 and (ri[0].strip() or ri[1].strip()):
            ri_pad = ri + [""] * max(0, 13 - len(ri))
            car_i = normalizar_carimbo(ri_pad[0])
            nm_i = normalizar_texto(ri_pad[1])
            ins_existentes[(car_i, nm_i)] = (nl_i, ri_pad)
            if car_i:
                ins_por_carimbo[car_i] = (nl_i, ri_pad)

    fim_efetivo = min(len(resp_rows), linha_fim) if linha_fim else len(resp_rows)

    updates_resp = []
    updates_ins_aval = []
    novas_linhas_ins: list[list[str]] = []
    stats = {
        "analisadas": 0,
        "sim": 0,
        "nao": 0,
        "aguardando_godata": 0,
        "sem_correspondencia": 0,
        "ja_em_inseridos": 0,
        "novos_em_inseridos": 0,
        "aval_atualizadas": 0,
        "aval_atendido": 0,
        "aval_parcial": 0,
        "aval_negado": 0,
        "aval_pendente": 0,
    }
    linhas_cod_usadas: set[int] = set()

    for nl_r in range(linha_inicio, fim_efetivo + 1):
        rr = resp_rows[nl_r - 1]
        rr_pad = rr + [""] * (len(hdr_r) - len(rr))
        car_r = normalizar_carimbo(rr_pad[r_carimbo])
        nm_r = normalizar_texto(rr_pad[r_nome])
        if not car_r and not nm_r:
            continue

        # Localizar correspondência na CODIFICADO (exato carimbo+nome; fallback carimbo único)
        match_c = None
        for nl_c, rc_pad in cod_por_carimbo_nome.get((car_r, nm_r), []):
            if nl_c not in linhas_cod_usadas:
                match_c = (nl_c, rc_pad)
                break
        if match_c is None and car_r:
            for nl_c, rc_pad in cod_por_carimbo.get(car_r, []):
                if nl_c not in linhas_cod_usadas:
                    match_c = (nl_c, rc_pad)
                    break

        if match_c is None:
            stats["sem_correspondencia"] += 1
            continue

        nl_c, rc_pad = match_c
        linhas_cod_usadas.add(nl_c)
        stats["analisadas"] += 1

        st_robo = normalizar_texto(rc_pad[c_st])
        rel_texto = rc_pad[c_rel].strip()
        rel_norm = normalizar_texto(rel_texto)
        t2_norm = normalizar_texto(rc_pad[c_t2])
        dh_texto = rc_pad[c_dh].strip()

        # Determinar situação da linha
        if st_robo.startswith("inserido"):
            stats["sim"] += 1
            if rr_pad[r_ins_col].strip() != "Sim":
                updates_resp.append({
                    "range": rowcol_to_a1(nl_r, r_ins_col + 1),
                    "values": [["Sim"]],
                })

            # Preparar dados da avaliação do Go.Data (G..K), se já avaliado (exceto AGUARDANDO ANÁLISE)
            aval = _montar_avaliacao_siale(
                rc_pad[c_cls] if c_cls is not None else "",
                rc_pad[c_dt_av] if c_dt_av is not None else "",
                rc_pad[c_obs_av] if c_obs_av is not None else "",
                rc_pad[c_conf_v] if c_conf_v is not None else "",
            )
            if aval is not None:
                st_av = aval[2]
                if st_av == "Atendido":
                    stats["aval_atendido"] += 1
                elif st_av == "Parcialmente":
                    stats["aval_parcial"] += 1
                elif st_av == "Negado":
                    stats["aval_negado"] += 1
                elif st_av == "Pendente":
                    stats["aval_pendente"] += 1

            # Preparar transcrição ou atualização na aba 'Inseridos no SIALE'
            nome_final = rr_pad[r_nome].strip()
            if "@" in nome_final and rc_pad[c_nome].strip():
                nome_final = rc_pad[c_nome].strip()
            chave_i = (car_r, normalizar_texto(nome_final))
            existente_i = (
                ins_existentes.get(chave_i)
                or ins_existentes.get((car_r, nm_r))
                or (ins_por_carimbo.get(car_r) if car_r else None)
            )
            if existente_i is not None:
                stats["ja_em_inseridos"] += 1
                nl_i, ri_pad = existente_i
                # Atualiza G..K apenas se já foi avaliado no Go.Data e não sobrescreve verificação manual humana
                verif_atual = normalizar_texto(ri_pad[9])
                pode_atualizar = (not verif_atual) or (verif_atual == normalizar_texto(NOME_DIGITADOR))
                if aval is not None and pode_atualizar:
                    g_n, h_n, i_n, j_n, k_n = aval
                    # Preserva observação manual prévia se a nova vier vazia
                    k_final = k_n if k_n else ri_pad[10].strip()
                    atuais_gk = [ri_pad[6].strip(), ri_pad[7].strip(), ri_pad[8].strip(), ri_pad[9].strip(), ri_pad[10].strip()]
                    novos_gk = [g_n, h_n, i_n, j_n, k_final]
                    if novos_gk != atuais_gk:
                        updates_ins_aval.append({
                            "range": f"G{nl_i}:K{nl_i}",
                            "values": [novos_gk],
                        })
                        ri_pad[6:11] = novos_gk
                        stats["aval_atualizadas"] += 1
            else:
                data_dig = extrair_somente_data(dh_texto)
                g_n, h_n, i_n, j_n, k_n = aval if aval is not None else ("", "", "", "", "")
                # Colunas A–F + G–K (avaliação se houver) + L vazia + M (=MONTH(A{row}) preenchida ao gravar)
                nova_l = [
                    rr_pad[r_carimbo].strip(),
                    nome_final,
                    rr_pad[r_dn].strip(),
                    rr_pad[r_cs].strip(),
                    data_dig,
                    NOME_DIGITADOR,
                    g_n, h_n, i_n, j_n, k_n, "",
                    "",  # placeholder da fórmula na col M
                ]
                novas_linhas_ins.append(nova_l)
                ins_existentes[chave_i] = (-1, nova_l)
                if car_r:
                    ins_por_carimbo[car_r] = (-1, nova_l)
                stats["novos_em_inseridos"] += 1

        elif (not st_robo) and (
            (rel_norm == "ok" and not t2_norm)
            or (t2_norm.startswith("ok"))
        ):
            # Caso aprovado que ainda aguarda ser digitado no Go.Data — não marcar como 'Não'
            stats["aguardando_godata"] += 1
            continue

        else:
            stats["nao"] += 1
            if rr_pad[r_ins_col].strip() != "Não":
                updates_resp.append({
                    "range": rowcol_to_a1(nl_r, r_ins_col + 1),
                    "values": [["Não"]],
                })
            obs_nova = rel_texto
            if obs_nova and rr_pad[r_obs_col].strip() != obs_nova:
                updates_resp.append({
                    "range": rowcol_to_a1(nl_r, r_obs_col + 1),
                    "values": [[obs_nova]],
                })

    print(
        f"Análise concluída (Respostas 2026 L{linha_inicio}..L{fim_efetivo}) | "
        f"Correspondidas={stats['analisadas']} | Sim={stats['sim']} | Não={stats['nao']} | "
        f"Aguardando Go.Data (mantidas em branco)={stats['aguardando_godata']} | "
        f"Sem correspondência na CODIFICADO={stats['sem_correspondencia']}"
    )
    print(
        f"Aba 'Inseridos no SIALE': já existentes={stats['ja_em_inseridos']} | "
        f"novas linhas a transcrever={stats['novos_em_inseridos']} | "
        f"avaliações Go.Data a atualizar em linhas existentes={stats['aval_atualizadas']} "
        f"(Atendido={stats['aval_atendido']}, Parcialmente={stats['aval_parcial']}, "
        f"Negado={stats['aval_negado']}, Pendente={stats['aval_pendente']}) | "
        f"células a atualizar em 'Respostas 2026'={len(updates_resp)}"
    )

    if dry_run:
        print("[DRY-RUN] Nenhuma alteração foi gravada na planilha oficial.")
        if updates_ins_aval:
            print("Amostra avaliações a gravar em 'Inseridos no SIALE' (primeiras 5):")
            for up in updates_ins_aval[:5]:
                print(" ", up["range"], "->", up["values"][0])
        if novas_linhas_ins:
            print("Amostra novas linhas em 'Inseridos no SIALE' (primeiras 3):")
            for amostra in novas_linhas_ins[:3]:
                print(" ", amostra[:11])
        return

    # 1. Atualizar aba 'Respostas 2026' em lote
    if updates_resp:
        ws_resp.batch_update(updates_resp, value_input_option="USER_ENTERED")
        print(f"[OK] Aba '{ABA_RESPOSTAS_OFICIAL}' atualizada ({len(updates_resp)} célula(s) gravadas).")
    else:
        print(f"[OK] Aba '{ABA_RESPOSTAS_OFICIAL}' já estava 100% atualizada.")

    # 2. Atualizar avaliações do Go.Data em linhas já existentes de 'Inseridos no SIALE'
    if updates_ins_aval:
        ws_ins.batch_update(updates_ins_aval, value_input_option="USER_ENTERED")
        print(
            f"[OK] Aba '{ABA_INSERIDOS_OFICIAL}': {len(updates_ins_aval)} linha(s) existente(s) "
            f"atualizada(s) com avaliação do Go.Data (Data, Pendência, Status, Verificado='robô')."
        )

    # 3. Anexar novas linhas na aba 'Inseridos no SIALE'
    if novas_linhas_ins:
        ultima_ins = _ultima_linha_nao_vazia(ins_rows)
        linha_inicio_ins = ultima_ins + 1
        for offset, linha_vals in enumerate(novas_linhas_ins):
            ln_dest = linha_inicio_ins + offset
            linha_vals[12] = f"=MONTH(A{ln_dest})"

        linhas_necessarias = linha_inicio_ins + len(novas_linhas_ins) + 20
        if ws_ins.row_count < linhas_necessarias:
            ws_ins.resize(rows=linhas_necessarias, cols=max(ws_ins.col_count, 13))

        ws_ins.update(
            range_name=f"A{linha_inicio_ins}",
            values=novas_linhas_ins,
            value_input_option="USER_ENTERED",
        )
        linha_fim_ins = linha_inicio_ins + len(novas_linhas_ins) - 1
        print(
            f"[OK] Aba '{ABA_INSERIDOS_OFICIAL}' atualizada: {len(novas_linhas_ins)} caso(s) "
            f"anexado(s) em L{linha_inicio_ins}..L{linha_fim_ins} (digitador='{NOME_DIGITADOR}')."
        )
    elif not updates_ins_aval:
        print(f"[OK] Aba '{ABA_INSERIDOS_OFICIAL}' já estava 100% atualizada.")


def main():
    parser = argparse.ArgumentParser(
        description="Atualizar Planilha Oficial 2026 (CODIFICADO -> Respostas 2026 e Inseridos no SIALE)."
    )
    parser.add_argument("--dry-run", action="store_true", help="Simula sem gravar na planilha oficial.")
    parser.add_argument("--linha-inicio", type=int, default=LINHA_INICIAL_RESPOSTAS, help="Linha inicial em Respostas 2026.")
    parser.add_argument("--linha-fim", type=int, default=None, help="Linha final opcional em Respostas 2026.")
    args = parser.parse_args()
    atualizar_planilha_oficial_2026(
        dry_run=args.dry_run,
        linha_inicio=args.linha_inicio,
        linha_fim=args.linha_fim,
    )


if __name__ == "__main__":
    main()
