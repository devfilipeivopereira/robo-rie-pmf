"""
Conferência de Avaliações no Go.Data -> CODIFICADO e Aba acompanhamento
=======================================================================
1. Consulta em modo SOMENTE LEITURA todos os casos já inseridos no Go.Data (pelo ID GO.DATA).
2. Grava na aba CODIFICADO (colunas X a AC, criadas automaticamente se faltarem):
   - CLASSIFICAÇÃO GO.DATA
   - RESPONSÁVEL AVALIAÇÃO          (para todos, exceto AGUARDANDO ANÁLISE)
   - DATA AVALIAÇÃO                 (para todos, exceto AGUARDANDO ANÁLISE)
   - OBSERVAÇÕES AVALIAÇÃO          (para todos, exceto AGUARDANDO ANÁLISE)
   - IMUNOBIOLÓGICOS APRAZADOS      (doses aprazadas pela Regional)
   - CONFERÊNCIA VACINAS (APRAZADO) (confere se TODAS as vacinas solicitadas foram aprazadas)
3. Repassa automaticamente todos os casos 'Aprazado' e 'Negado' (sem duplicar) para a aba
   'acompanhamento' (ao lado da aba CODIFICADO, na planilha RIE 2026 PARA DIGITAR):
   - Vacina aprazada: VACINA + DOSE e STATUS DA VACINA em branco (''), conforme padrão da equipe.
   - Vacina negada (ou não aprazada em caso parcial): VACINA + DOSE e STATUS DA VACINA = 'Negada'.
   - EVOLUÍDO = FALSE, Feito por em branco e fórmula '=MONTH(A{linha})' em Mês de entrada.

Uso:
  python conferir_avaliacoes_godata.py           # Atualiza CODIFICADO e acompanhamento
  python conferir_avaliacoes_godata.py --dry-run # Simula sem gravar
"""

import argparse
from datetime import date, datetime
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

import gspread
from gspread.utils import rowcol_to_a1
from google.oauth2.service_account import Credentials

from env_loader import carregar_env

carregar_env()

SPREADSHEET_TRABALHO_ID = os.environ.get("SPREADSHEET_TRABALHO_ID", "").strip()
ABA_ORIGINAL = os.environ.get("ABA_ORIGINAL", "ORIGINAL").strip()
ABA_CODIFICADO = os.environ.get("ABA_CODIFICADO", "CODIFICADO").strip()
ABA_ACOMPANHAMENTO = os.environ.get("ABA_ACOMPANHAMENTO", "acompanhamento").strip()

OUTBREAK_ID = os.environ.get("GODATA_OUTBREAK_ID", "").strip()
GODATA_API_BASE = os.environ.get("GODATA_API_BASE", "https://godata.saude.sc.gov.br/api").strip()
ARQUIVO_CREDENCIAIS = os.environ.get("GOOGLE_CREDENTIALS_FILE", "credenciais.json").strip()
ARQUIVO_AUDITORIA_ANEXOS = "auditoria_anexos.json"

COL_CLASSIFICACAO = "CLASSIFICAÇÃO GO.DATA"
COL_RESPONSAVEL = "RESPONSÁVEL AVALIAÇÃO"
COL_DATA_AVAL = "DATA AVALIAÇÃO"
COL_OBS_AVAL = "OBSERVAÇÕES AVALIAÇÃO"
COL_IMUNOS_APRAZ = "IMUNOBIOLÓGICOS APRAZADOS"
COL_CONF_VAC = "CONFERÊNCIA VACINAS (APRAZADO)"

COLUNAS_AVALIACAO = [
    COL_CLASSIFICACAO,
    COL_RESPONSAVEL,
    COL_DATA_AVAL,
    COL_OBS_AVAL,
    COL_IMUNOS_APRAZ,
    COL_CONF_VAC,
]

# Mapeamento dos 66 códigos de 'imuno_aprazados' no Go.Data -> (chave_canonica, nome_aba_acompanhamento, dose)
MAPA_IMUNO_APRAZADO: dict[str, tuple[str, str, str]] = {
    "DU_VPC20": ("vpc20", "Pneumo 20", "DU"),
    "D1_VPC20": ("vpc20", "Pneumo 20", "D1"),
    "D2_VPC20": ("vpc20", "Pneumo 20", "D2"),
    "D3_VPC20": ("vpc20", "Pneumo 20", "D3"),
    "REF_VPC20": ("vpc20", "Pneumo 20", "REF"),
    "DA_VPC20": ("vpc20", "Pneumo 20", "DA"),
    "D1_REV_VPC20": ("vpc20", "Pneumo 20", "D1"),
    "D2_REV_VPC20": ("vpc20", "Pneumo 20", "D2"),
    "D3_REV_VPC20": ("vpc20", "Pneumo 20", "D3"),
    "D1_HA": ("ha", "Hep A", "D1"),
    "D2_HA": ("ha", "Hep A", "D2"),
    "D1_HAmenor18": ("ha", "Hep A", "D1"),
    "D2_HAmenor18": ("ha", "Hep A", "D2"),
    "D1_HB": ("hb", "Hep B", "D1"),
    "D2_HB": ("hb", "Hep B", "D2"),
    "D3_HB": ("hb", "Hep B", "D3"),
    "D4_HB": ("hb", "Hep B", "D4"),
    "D1_HPV4": ("hpv", "HPV", "D1"),
    "D2_HPV4": ("hpv", "HPV", "D2"),
    "D3_HPV4": ("hpv", "HPV", "D3"),
    "DU_Hib": ("hib", "HIB", "DU"),
    "D1_Hib": ("hib", "HIB", "D1"),
    "D2_Hib": ("hib", "HIB", "D2"),
    "D3_Hib": ("hib", "HIB", "D3"),
    "DU_MenACWY": ("menacwy", "Meningo ACWY", "DU"),
    "D1_MenACWY": ("menacwy", "Meningo ACWY", "D1"),
    "D2_MenACWY": ("menacwy", "Meningo ACWY", "D2"),
    "REF_MenACWY": ("menacwy", "Meningo ACWY", "REF"),
    "DU_MenC": ("menc", "Meningo C", "DU"),
    "D1_MenC": ("menc", "Meningo C", "D1"),
    "D2_MenC": ("menc", "Meningo C", "D2"),
    "REF_MenC": ("menc", "Meningo C", "REF"),
    "DU_VZ": ("vz", "Varicela", "DU"),
    "D1_VZ": ("vz", "Varicela", "D1"),
    "D2_VZ": ("vz", "Varicela", "D2"),
    "D1_DTPa/Hib/HB/VIP": ("hexa", "Hexa", "D1"),
    "D2_DTPa/Hib/HB/VIP": ("hexa", "Hexa", "D2"),
    "D3_DTPa/Hib/HB/VIP": ("hexa", "Hexa", "D3"),
    "REF_DTPa/Hib/HB/VIP": ("hexa", "Hexa", "REF"),
    "dTpa": ("dtpa_adulto", "dTpa (adulto)", "DU"),
    "DTPa_inf": ("dtpa_inf", "DTPa (infantil)", "D1"),
    "REF_DTPa_inf": ("dtpa_inf", "DTPa (infantil)", "REF"),
    "DTP": ("dtp", "DTPa (infantil)", "D1"),
    "DT": ("dt", "DT (infantil)", "D1"),
    "D1_VIP": ("vip", "VIP", "D1"),
    "D2_VIP": ("vip", "VIP", "D2"),
    "D3_VIP": ("vip", "VIP", "D3"),
    "SCR": ("scr", "VTV - APLV", "D1"),
    "FA": ("fa", "Febre Amarela", "DU"),
    "INF3": ("inf3", "Influenza", "DU"),
    "DU_COV19": ("covid", "Covid 5a", "DU"),
    "D1_COV19": ("covid", "Covid 5a", "D1"),
    "D2_COV19": ("covid", "Covid 5a", "D2"),
    "D3_COV19": ("covid", "Covid 5a", "D3"),
    "REF1_COV19": ("covid", "Covid 5a", "REF"),
    "REF2_COV19": ("covid", "Covid 5a", "REF"),
    "NIRSE50": ("nirse", "VSR", "DU"),
    "NIRSE100": ("nirse", "VSR", "DU"),
    "NIRSE200": ("nirse", "VSR", "DU"),
    "D1_MPOX": ("mpox", "MPOX", "D1"),
    "D2_MPOX": ("mpox", "MPOX", "D2"),
    "IGHAT": ("ighat", "Imun. antitetânica", "DU"),
    "IGHAHB": ("ighahb", "Imun. globulina B", "DU"),
    "IGHAR": ("ighar", "IGHAR", "DU"),
    "IGHAVZ": ("ighavz", "Imun. anti varicela", "DU"),
}

ORDEM_DOSES = {"DU": 0, "D1": 1, "D2": 2, "D3": 3, "D4": 4, "REF": 5, "DA": 6}
DOSES_VALIDAS_ACOMP = {"DU", "D1", "D2", "D3", "REF"}
CHAVES_DOSE_UNICA = {"vpc20", "dtpa_adulto", "fa", "inf3", "ighat", "ighahb", "ighar", "ighavz"}
COR_ROSA_BEBE = {"red": 1.0, "green": 0.85, "blue": 0.91}


def _parse_data_flex(valor: object) -> date | None:
    s = str(valor or "").strip()
    if not s:
        return None
    m_br = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b", s)
    if m_br:
        d, m, a = int(m_br.group(1)), int(m_br.group(2)), int(m_br.group(3))
        if a < 100:
            hoje_yy = datetime.now().year % 100
            a += 2000 if a <= hoje_yy else 1900
        try:
            return date(a, m, d)
        except ValueError:
            return None
    m_iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    return None


def _calcular_idade_anos(dn_str: object, data_ref_str: object = "") -> int | None:
    dn = _parse_data_flex(dn_str)
    if dn is None:
        return None
    ref = _parse_data_flex(data_ref_str) or datetime.now().date()
    idade = ref.year - dn.year - ((ref.month, ref.day) < (dn.month, dn.day))
    if 0 <= idade <= 130:
        return idade
    return None


def _mapear_layout_acompanhamento(hdr_ac: list[str]) -> tuple[list[tuple[int, int, int, int | None]], int, int]:
    """
    Lê dinamicamente o cabeçalho da aba 'acompanhamento' e retorna:
      - lista de slots (col_vac_0b, col_dose_0b, col_status_0b, col_nota_0b_ou_None)
      - índice 0-based da coluna 'Mês de entrada'
      - largura total da linha
    """
    slots_layout: list[tuple[int, int, int, int | None]] = []
    idx_mes: int | None = None
    i = 0
    n = len(hdr_ac)
    while i < n:
        h = normalizar_texto(hdr_ac[i])
        if re.match(r"^vacina\s*\d+$", h):
            col_vac = i
            col_dose = i + 1 if i + 1 < n and "dose" in normalizar_texto(hdr_ac[i + 1]) else i + 1
            col_st = i + 2 if i + 2 < n and "status" in normalizar_texto(hdr_ac[i + 2]) else i + 2
            col_nota: int | None = None
            if i + 3 < n and "nota" in normalizar_texto(hdr_ac[i + 3]):
                col_nota = i + 3
                i += 4
            else:
                i += 3
            slots_layout.append((col_vac, col_dose, col_st, col_nota))
            continue
        if "mes" in h and "entrada" in h:
            idx_mes = i
        i += 1

    if not slots_layout:
        # Fallback padrão caso o cabeçalho esteja vazio: 6 blocos de 4 colunas + Mês de entrada
        slots_layout = [(6 + s * 4, 7 + s * 4, 8 + s * 4, 9 + s * 4) for s in range(6)]
    if idx_mes is None:
        ult_col = max((c_n if c_n is not None else c_s) for _, _, c_s, c_n in slots_layout)
        idx_mes = ult_col + 1
    largura = max(len(hdr_ac), idx_mes + 1)
    return slots_layout, idx_mes, largura


def _coletar_celulas_pneumo20_menor_5(
    linhas_ac_por_num: dict[int, list[str]],
    slots_layout: list[tuple[int, int, int, int | None]] | None = None,
) -> list[tuple[int, int, str, int, str]]:
    """Retorna [(linha_1b, col_0b, nome, idade_anos, texto_vacina)] p/ Pneumo 20 em menores de 5 anos."""
    cols_vac = [s[0] for s in slots_layout] if slots_layout else [6 + s_i * 4 for s_i in range(6)]
    celulas: list[tuple[int, int, str, int, str]] = []
    for ln in sorted(linhas_ac_por_num):
        row = linhas_ac_por_num[ln]
        nome = str(row[1]).strip() if len(row) > 1 else ""
        if not nome:
            continue
        dn = row[2] if len(row) > 2 else ""
        car = row[0] if len(row) > 0 else ""
        idade = _calcular_idade_anos(dn, car)
        if idade is None or idade >= 5:
            continue
        for col_0b in cols_vac:
            vac = str(row[col_0b]).strip() if col_0b < len(row) else ""
            if vac and canonizar_vacina_solicitada(vac)[0] == "vpc20":
                celulas.append((ln, col_0b, nome, idade, vac))
    return celulas


def normalizar_texto(texto: object) -> str:
    if not texto:
        return ""
    sem = unicodedata.normalize("NFKD", str(texto))
    sem = "".join(ch for ch in sem if not unicodedata.combining(ch))
    return " ".join(sem.lower().split()).strip()


def normalizar_carimbo(texto: object) -> str:
    return " ".join(str(texto or "").split()).strip()


def canonizar_vacina_solicitada(nome_vac: str) -> tuple[str, str]:
    """Converte o nome da vacina (CODIFICADO ou ORIGINAL) para (chave_canonica, nome_aba_acompanhamento)."""
    t = normalizar_texto(nome_vac)
    if any(k in t for k in ("vpc20", "pneumococica 20", "pneumo 20", "pneumo20", "pneumo 23", "pneumococica 23", "pneumo 13", "pneumococica 13", "pneumo 15", "pneumococica 15", "pn15", "pn 15", "pn20", "pn23", "pn13", "pnemo", "vpp23", "vpp 23", "ppv23", "vpc13", "vpc 13", "pcv13", "vpc15", "prevenar", "pneumovax")):
        return "vpc20", "Pneumo 20"
    if "hepatite a" in t or t == "ha":
        return "ha", "Hep A"
    if "hepatite b" in t or t == "hb":
        return "hb", "Hep B"
    if "hpv" in t:
        return "hpv", "HPV"
    if "haemophilus" in t or "hemophilus" in t or "(hib)" in t or " hib" in t or t.endswith("hib") or t == "hib":
        return "hib", "HIB"
    if "acwy" in t:
        return "menacwy", "Meningo ACWY"
    if ("meningo" in t and re.search(r"\bb\b", t)) or t == "menb":
        return "menb", "Meningo B"
    if "meningococica c" in t or "meningo c" in t or "menc" in t:
        return "menc", "Meningo C"
    if ("herpes" in t or "shingrix" in t or ("zoster" in t and "varicela" not in t)):
        return "hz", "Herpes Zoster"
    if "varicela" in t or "(vz)" in t or t == "vz":
        return "vz", "Varicela"
    if "hexa" in t:
        return "hexa", "Hexa"
    if ("dtpa" in t and ("infantil" in t or "crianca" in t)) or "pertussis acelular" in t:
        return "dtpa_inf", "DTPa (infantil)"
    if "tipo adulto" in t or "dtpa" in t:
        return "dtpa_adulto", "dTpa (adulto)"
    if re.fullmatch(r"dt(\s*\(infantil\))?", t):
        return "dt", "DT (infantil)"
    if "covid" in t:
        return "covid", "Covid 5a"
    if "triplice viral" in t or "sarampo" in t or "aplv" in t or t == "vtv":
        return "scr", "VTV - APLV"
    if "febre amarela" in t:
        return "fa", "Febre Amarela"
    if "influenza" in t or "gripe" in t:
        return "inf3", "Influenza"
    if "pox" in t or "monkey" in t:
        return "mpox", "MPOX"
    if "dengue" in t or "qdenga" in t:
        return "dengue", "Dengue"
    if any(k in t for k in ("nirsevimabe", "nirse", "vsr", "sincicial", "sincial", "abrysvo", "arexvy")):
        return "nirse", "VSR"
    if "poliomielite" in t or "(vip)" in t or t == "vip":
        return "vip", "VIP"
    if "imunoglobulina" in t and "hepatite b" in t:
        return "ighahb", "Imun. globulina B"
    if "imunoglobulina" in t and "varicela" in t:
        return "ighavz", "Imun. anti varicela"
    if "imunoglobulina" in t and "tetan" in t:
        return "ighat", "Imun. antitetânica"
    return t, nome_vac.strip()


def _extrair_vacinas_original(texto_orig: str) -> dict[str, str]:
    """Extrai mapa {chave_canonica: nome_acomp} das vacinas listadas na aba ORIGINAL."""
    if not texto_orig or not str(texto_orig).strip():
        return {}
    # Remove apenas observações longas entre parênteses (ex.: '( Obrigatório anexar exame ... )')
    limpo = re.sub(r"\([^)]{25,}\)", "", str(texto_orig))
    # Divide por vírgula, ponto e vírgula, quebra de linha ou barra
    partes_raw = [p.strip() for p in re.split(r"[,;\n/]+", limpo) if p.strip()]
    partes: list[str] = []
    for p in partes_raw:
        # Divide casos como 'VSR - Zoster' preservando 'Hemophilus Influenzae tipo B - HIB' e 'VTV - APLV'
        if " - " in p and not any(k in normalizar_texto(p) for k in ("hib", "aplv", "influenzae")):
            partes.extend([sub.strip() for sub in p.split(" - ") if sub.strip()])
        else:
            partes.append(p)

    mapa: dict[str, str] = {}
    for p in partes:
        ch, nm = canonizar_vacina_solicitada(p)
        if ch and ch not in mapa:
            mapa[ch] = nm
    return mapa


def _carregar_auditoria_anexos() -> dict[int, dict]:
    if not os.path.exists(ARQUIVO_AUDITORIA_ANEXOS):
        return {}
    try:
        with open(ARQUIVO_AUDITORIA_ANEXOS, "r", encoding="utf-8") as f:
            raw = json.load(f)
        por_linha = raw.get("por_linha", {}) if isinstance(raw, dict) else {}
        return {int(k): v for k, v in por_linha.items() if str(k).isdigit() and isinstance(v, dict)}
    except Exception:
        return {}


def _extrair_vacinas_extras_prescricao(reg_aud: dict | None, mapa_cod: dict[str, str]) -> dict[str, str]:
    """Identifica vacinas extras pedidas na prescrição (registradas na auditoria) que não foram ao Go.Data."""
    if not reg_aud:
        return {}
    extras: dict[str, str] = {}

    # 1. Campo estruturado gravado pela triagem automática (novos lotes)
    for item in reg_aud.get("vacinas_extras_prescricao") or []:
        ch, nm = canonizar_vacina_solicitada(str(item))
        if ch and ch not in mapa_cod and ch not in extras:
            extras[ch] = nm

    # 2. Varredura conservadora nos textos da prescrição auditada para vacinas clássicas fora do Go.Data
    txt = normalizar_texto(
        f"{reg_aud.get('presc_indicacao_lida', '')} {reg_aud.get('resumo_planilha', '')}"
    )
    if txt:
        regras_extras = [
            (r"\b(vsr|sincicial|sincial|abrysvo|arexvy)\b", "nirse", "VSR"),
            (r"\b(herpes\s*[-]?\s*zoster|shingrix)\b", "hz", "Herpes Zoster"),
            (r"\b(meningo\s*b|meningococica\s*b|menb|bexsero)\b", "menb", "Meningo B"),
            (r"\b(mpox|monkey\s*pox|m\s*pox)\b", "mpox", "MPOX"),
            (r"\b(dengue|qdenga)\b", "dengue", "Dengue"),
        ]
        for padrao, ch, nm in regras_extras:
            if ch not in mapa_cod and ch not in extras and re.search(padrao, txt):
                extras[ch] = nm
    return extras


def _extrair_qa_valor(qa: dict, chave: str):
    itens = (qa or {}).get(chave)
    if not isinstance(itens, list) or not itens:
        return None
    for it in itens:
        if isinstance(it, dict) and "value" in it and it["value"] not in (None, "", []):
            return it["value"]
    return None


def _formatar_data_iso(valor: object) -> str:
    s = str(valor or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    m_br = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", s)
    if m_br:
        return m_br.group(1)
    return s


def _encurtar_cs(cs_cod: str, cs_orig: str = "") -> str:
    if cs_orig and str(cs_orig).strip():
        return str(cs_orig).strip()
    s = str(cs_cod or "").strip()
    s = re.sub(r"^\d+\s*-\s*", "", s)
    s = re.sub(r"^CS\s+", "", s, flags=re.I)
    return s.strip()


def _login_e_buscar_casos_godata(visual_ids: list[str]) -> tuple[dict[str, dict], dict[str, str]]:
    user = os.environ.get("GODATA_USER", "").strip()
    pwd = os.environ.get("GODATA_PASS", "").strip()
    if not (user and pwd):
        raise RuntimeError(
            "Credenciais do Go.Data não configuradas. Defina GODATA_USER e GODATA_PASS no arquivo .env."
        )

    req_l = urllib.request.Request(
        f"{GODATA_API_BASE}/users/login",
        data=json.dumps({"email": user, "password": pwd}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req_l, timeout=30) as resp:
        tok = json.loads(resp.read().decode("utf-8"))["id"]

    def api_get(path: str):
        req = urllib.request.Request(f"{GODATA_API_BASE}{path}", headers={"Authorization": tok}, method="GET")
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))

    lang = api_get("/languages/portuguese_pt/language-tokens")
    pt = {t["token"]: t["translation"] for t in lang.get("tokens", [])}

    por_vid: dict[str, dict] = {}
    # Busca em lotes de 150 IDs para manter a URL curta e rápida
    for i in range(0, len(visual_ids), 150):
        lote = visual_ids[i : i + 150]
        filtro = {
            "where": {"visualId": {"inq": lote}},
            "fields": ["id", "visualId", "firstName", "classification", "questionnaireAnswers", "deleted"],
            "limit": 300,
        }
        url = f"/outbreaks/{OUTBREAK_ID}/cases?filter={urllib.parse.quote(json.dumps(filtro))}"
        for c in api_get(url):
            if not c.get("deleted") and c.get("visualId"):
                por_vid[str(c["visualId"]).strip()] = c

    return por_vid, pt


def _normalizar_classificacao_rotulo(token_cls: str, pt: dict[str, str]) -> str:
    txt = pt.get(token_cls, token_cls) if token_cls else ""
    return " ".join(str(txt).split()).strip()


def _analisar_imunos_aprazados(codigos_raw: object) -> list[tuple[str, str, str]]:
    """Retorna lista de (chave_canonica, nome_acomp, dose) a partir de imuno_aprazados do Go.Data."""
    if not codigos_raw:
        return []
    lista = codigos_raw if isinstance(codigos_raw, list) else [codigos_raw]
    saida: list[tuple[str, str, str]] = []
    for cod in lista:
        c = str(cod or "").strip()
        if not c or c == "0":
            continue
        if c in MAPA_IMUNO_APRAZADO:
            saida.append(MAPA_IMUNO_APRAZADO[c])
        else:
            saida.append((normalizar_texto(c), c, ""))
    return saida


def _resumir_imunos_por_vacina(itens: list[tuple[str, str, str]]) -> tuple[dict[str, tuple[str, list[str]]], str]:
    """Agrupa doses por vacina canonica e retorna (mapa_por_chave, texto_legivel)."""
    agrupado: dict[str, tuple[str, list[str]]] = {}
    for chave, nome_ac, dose in itens:
        if chave not in agrupado:
            agrupado[chave] = (nome_ac, [])
        if dose and dose not in agrupado[chave][1]:
            agrupado[chave][1].append(dose)

    partes_txt = []
    for chave, (nome_ac, doses) in agrupado.items():
        doses_ord = sorted(doses, key=lambda d: ORDEM_DOSES.get(d, 99))
        agrupado[chave] = (nome_ac, doses_ord)
        if doses_ord:
            partes_txt.append(f"{nome_ac} ({', '.join(doses_ord)})")
        else:
            partes_txt.append(nome_ac)
    return agrupado, "; ".join(partes_txt)


def _garantir_colunas_avaliacao(planilha, ws_cod, hdr_cod: list[str]) -> dict[str, int]:
    """Garante a existência das 6 colunas de avaliação (X..AC) na aba CODIFICADO. Retorna índices 1-based."""
    mapa: dict[str, int] = {}
    novas_cols: list[tuple[int, str]] = []
    hdr_atual = list(hdr_cod)

    for nome_col in COLUNAS_AVALIACAO:
        alvo = normalizar_texto(nome_col)
        achou = None
        for idx, h in enumerate(hdr_atual, start=1):
            if normalizar_texto(h) == alvo:
                achou = idx
                break
        if achou is not None:
            mapa[nome_col] = achou
        else:
            hdr_atual.append(nome_col)
            col_1b = len(hdr_atual)
            mapa[nome_col] = col_1b
            novas_cols.append((col_1b, nome_col))

    if novas_cols:
        if ws_cod.col_count < len(hdr_atual):
            ws_cod.resize(rows=ws_cod.row_count, cols=len(hdr_atual))
        ws_cod.batch_update(
            [{"range": rowcol_to_a1(1, c1), "values": [[nm]]} for c1, nm in novas_cols],
            value_input_option="RAW",
        )
        reqs = [
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws_cod.id,
                        "startRowIndex": 0,
                        "endRowIndex": 1,
                        "startColumnIndex": c1 - 1,
                        "endColumnIndex": c1,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.85, "green": 0.91, "blue": 0.98},
                            "textFormat": {"bold": True},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat.bold)",
                }
            }
            for c1, _ in novas_cols
        ]
        planilha.batch_update({"requests": reqs})
    return mapa


def _classificacao_pendente_conferencia(cls_atual: str) -> bool:
    """
    Retorna True APENAS quando a classificação atual na CODIFICADO estiver vazia ou for
    'AGUARDANDO ANÁLISE'. Casos já classificados (Aprazado, Negado, Pendente, Óbito,
    Duplicado ou ajustados manualmente) NÃO são reconsultados nem sobrescritos.
    """
    t = normalizar_texto(cls_atual)
    return (not t) or ("aguardando" in t)


def conferir_avaliacoes_godata(dry_run: bool = False, reprocessar_paciente: str = ""):
    creds = Credentials.from_service_account_file(
        ARQUIVO_CREDENCIAIS,
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    gc = gspread.authorize(creds)

    sh_trab = gc.open_by_key(SPREADSHEET_TRABALHO_ID)
    ws_orig = sh_trab.worksheet(ABA_ORIGINAL)
    ws_cod = sh_trab.worksheet(ABA_CODIFICADO)
    orig_rows = ws_orig.get_all_values()
    cod_rows = ws_cod.get_all_values()
    if len(cod_rows) < 2:
        print("Aba CODIFICADO vazia.")
        return

    # Mapas da aba ORIGINAL: CS curto e vacinas originalmente solicitadas na coluna K
    cs_curto_por_linha: dict[int, str] = {}
    vac_orig_por_chave: dict[tuple[str, str], str] = {}
    vac_orig_por_linha: dict[int, str] = {}
    if len(orig_rows) >= 2:
        hdr_o = orig_rows[0]
        idx_cs_o = hdr_o.index("CS responsável pela solicitação")
        idx_nm_o = hdr_o.index("Nome do paciente")
        idx_vac_o = hdr_o.index("Imunobiológicos solicitados")
        for nl_o, ro in enumerate(orig_rows[1:], start=2):
            if idx_cs_o < len(ro):
                cs_curto_por_linha[nl_o] = ro[idx_cs_o].strip()
            vac_o_txt = ro[idx_vac_o].strip() if idx_vac_o < len(ro) else ""
            vac_orig_por_linha[nl_o] = vac_o_txt
            if idx_nm_o < len(ro) and ro[idx_nm_o].strip():
                vac_orig_por_chave[(normalizar_carimbo(ro[0]), normalizar_texto(ro[idx_nm_o]))] = vac_o_txt

    hdr_c = cod_rows[0]
    idx_car = 0
    idx_nome = hdr_c.index("Nome do paciente")
    idx_dn = hdr_c.index("Data de nascimento")
    idx_mae = next((i for i, h in enumerate(hdr_c) if normalizar_texto(h) == normalizar_texto("Nome da mãe")), None)
    idx_cs = hdr_c.index("CS responsável pela solicitação")
    idx_vac = hdr_c.index("Imunobiológicos solicitados")
    idx_st = hdr_c.index("STATUS ROBÔ")
    idx_id = hdr_c.index("ID GO.DATA")
    idx_cls_atual = next(
        (i for i, h in enumerate(hdr_c) if normalizar_texto(h) == normalizar_texto(COL_CLASSIFICACAO)),
        None,
    )

    alvo_reproc = normalizar_texto(reprocessar_paciente)

    # Coletar APENAS as linhas inseridas no Go.Data ainda pendentes (vazio ou AGUARDANDO ANÁLISE),
    # preservando integralmente os casos já classificados/alterados manualmente.
    linhas_inseridas: list[tuple[int, list[str], str]] = []
    pulados_ja_classificados = 0
    ativos_por_nome_mae: dict[tuple[str, str], list[tuple[int, str, str]]] = {}
    ativos_por_nome: dict[str, list[tuple[int, str, str]]] = {}

    for nl, r in enumerate(cod_rows[1:], start=2):
        rp = r + [""] * (len(hdr_c) - len(r))
        if not normalizar_texto(rp[idx_st]).startswith("inserido"):
            continue
        vid = str(rp[idx_id]).strip()
        if not vid:
            continue
        cls_atual = rp[idx_cls_atual].strip() if idx_cls_atual is not None else ""
        nm_a = normalizar_texto(rp[idx_nome])
        mae_a = normalizar_texto(rp[idx_mae]) if idx_mae is not None else ""

        if alvo_reproc:
            if alvo_reproc in nm_a:
                linhas_inseridas.append((nl, rp, vid))
            continue

        if _classificacao_pendente_conferencia(cls_atual):
            linhas_inseridas.append((nl, rp, vid))
        else:
            pulados_ja_classificados += 1
            # Indexa casos já avaliados na planilha (sem reconsultar) para detecção de duplicados/mesclados
            cls_norm_a = normalizar_texto(cls_atual)
            if not any(k in cls_norm_a for k in ("duplicado", "nao localizado")):
                info_a = (nl, vid, cls_atual)
                if nm_a:
                    ativos_por_nome.setdefault(nm_a, []).append(info_a)
                    if mae_a:
                        ativos_por_nome_mae.setdefault((nm_a, mae_a), []).append(info_a)

    if not linhas_inseridas:
        if alvo_reproc:
            print(f"Nenhum caso inserido encontrado para o paciente '{reprocessar_paciente}'.")
        else:
            print(
                f"Nenhum caso pendente ('AGUARDANDO ANÁLISE' ou em branco) para conferir no Go.Data "
                f"({pulados_ja_classificados} caso(s) já classificado(s) preservado(s) sem sobrescrever)."
            )
        return

    print(
        f"Consultando {len(linhas_inseridas)} caso(s) pendente(s) no Go.Data (somente leitura) | "
        f"{pulados_ja_classificados} caso(s) já avaliado(s) preservado(s) sem sobrescrever..."
    )
    por_vid, pt = _login_e_buscar_casos_godata([vid for _, _, vid in linhas_inseridas])

    # Completa o índice de ativos com os casos retornados agora pelo Go.Data
    for nl_a, rp_a, vid_a in linhas_inseridas:
        caso_a = por_vid.get(vid_a)
        if not caso_a:
            continue
        nm_a = normalizar_texto(rp_a[idx_nome])
        mae_a = normalizar_texto(rp_a[idx_mae]) if idx_mae is not None else ""
        cls_a = _normalizar_classificacao_rotulo(caso_a.get("classification") or "", pt)
        info_a = (nl_a, vid_a, cls_a)
        if nm_a:
            ativos_por_nome.setdefault(nm_a, []).append(info_a)
            if mae_a:
                ativos_por_nome_mae.setdefault((nm_a, mae_a), []).append(info_a)

    # Ler aba 'acompanhamento' (ao lado da aba CODIFICADO na mesma planilha)
    ws_ac = None
    for w in sh_trab.worksheets():
        if normalizar_texto(w.title) == normalizar_texto(ABA_ACOMPANHAMENTO):
            ws_ac = w
            break
    if ws_ac is None:
        raise RuntimeError(f"Aba '{ABA_ACOMPANHAMENTO}' não encontrada na planilha de trabalho.")
    ac_rows = ws_ac.get_all_values()
    hdr_ac = ac_rows[0] if ac_rows else []
    slots_layout, idx_mes_ac, largura_ac = _mapear_layout_acompanhamento(hdr_ac)
    num_slots_ac = len(slots_layout)

    ac_existentes: dict[tuple[str, str], tuple[int, list[str]]] = {}
    linhas_ac_por_num: dict[int, list[str]] = {}
    ultima_linha_ac = 1
    for idx_ac, ra in enumerate(ac_rows[1:], start=2):
        nome_a = ra[1].strip() if len(ra) > 1 else ""
        car_a = normalizar_carimbo(ra[0]) if len(ra) > 0 else ""
        if nome_a:
            ultima_linha_ac = idx_ac
            row_pad = ra + [""] * max(0, largura_ac - len(ra))
            ac_existentes[(car_a, normalizar_texto(nome_a))] = (idx_ac, row_pad)
            linhas_ac_por_num[idx_ac] = row_pad

    # Processar cada caso inserido
    resultados_cod: list[tuple[int, list[str], str]] = []  # (linha_1b, [6 cols], tipo_cls)
    novas_linhas_ac: list[list[object]] = []
    updates_ac_existentes: list[dict] = []

    cont = {
        "consultados": len(linhas_inseridas),
        "nao_encontrados_gd": 0,
        "duplicado_mesclado": 0,
        "aguardando": 0,
        "aprazado": 0,
        "aprazado_ok": 0,
        "aprazado_parcial": 0,
        "negado": 0,
        "pendente": 0,
        "obito": 0,
        "outro": 0,
        "ja_no_acomp": 0,
        "complementados_acomp": 0,
        "novos_no_acomp": 0,
    }
    alertas_parcial: list[str] = []
    alertas_excesso_slots: list[str] = []
    resumo_retiradas_pre: list[str] = []
    nao_localizados_det: list[str] = []
    duplicados_mesclados_det: list[str] = []

    for nl, rp, vid in linhas_inseridas:
        caso = por_vid.get(vid)
        if not caso:
            nm_norm = normalizar_texto(rp[idx_nome])
            mae_norm = normalizar_texto(rp[idx_mae]) if idx_mae is not None else ""
            cands_ativos = []
            if nm_norm and mae_norm:
                cands_ativos = [c for c in ativos_por_nome_mae.get((nm_norm, mae_norm), []) if c[0] != nl]
            if not cands_ativos and nm_norm:
                cands_ativos = [c for c in ativos_por_nome.get(nm_norm, []) if c[0] != nl]

            if cands_ativos:
                cands_ativos.sort(
                    key=lambda c: (
                        0 if normalizar_texto(c[2]).startswith("aprazado")
                        else (1 if "aguardando" in normalizar_texto(c[2]) else 2),
                        -c[0],
                    )
                )
                nl_at, vid_at, cls_at = cands_ativos[0]
                cont["duplicado_mesclado"] += 1
                duplicados_mesclados_det.append(
                    f"L{nl} ({rp[idx_nome].strip()} | ID {vid}) -> ativo na L{nl_at} (ID {vid_at} | {cls_at})"
                )
                resultados_cod.append(
                    (nl, [f"Duplicado/mesclado (ativo na L{nl_at} - ID {vid_at})", "", "", "", "", ""], "DUPLICADO")
                )
            else:
                cont["nao_encontrados_gd"] += 1
                nao_localizados_det.append(f"L{nl} ({rp[idx_nome].strip()} | ID {vid})")
                resultados_cod.append(
                    (nl, ["Não localizado no Go.Data (excluído/mesclado)", "", "", "", "", ""], "NAO_LOC")
                )
            continue

        cls_lbl = _normalizar_classificacao_rotulo(caso.get("classification") or "", pt)
        cls_norm = normalizar_texto(cls_lbl)
        qa = caso.get("questionnaireAnswers") or {}

        eh_aguardando = "aguardando" in cls_norm
        eh_aprazado = cls_norm.startswith("aprazado")
        eh_negado = cls_norm.startswith("negado")
        eh_pendente = cls_norm.startswith("pendente")
        eh_obito = "obito" in cls_norm

        if eh_aguardando:
            cont["aguardando"] += 1
            resultados_cod.append((nl, [cls_lbl, "", "", "", "", ""], "AGUARDANDO"))
            continue

        resp_aval = str(_extrair_qa_valor(qa, "nome_do_responsavel_pela_avaliacao") or "").strip()
        data_aval = _formatar_data_iso(_extrair_qa_valor(qa, "data_da_avaliacao") or "")
        obs_aval = " ".join(str(_extrair_qa_valor(qa, "observacoes_do_responsavel_pela_avaliacao") or "").split()).strip()
        imunos_raw = _extrair_qa_valor(qa, "imuno_aprazados")
        itens_apraz = _analisar_imunos_aprazados(imunos_raw)
        mapa_apraz, txt_apraz = _resumir_imunos_por_vacina(itens_apraz)

        # Vacinas solicitadas na planilha CODIFICADO (enviadas ao Go.Data)
        vacs_sol_lista = [v.strip() for v in re.split(r"[;\n|]+", rp[idx_vac]) if v.strip()]
        mapa_sol: dict[str, str] = {}
        for vs in vacs_sol_lista:
            ch, nm_ac = canonizar_vacina_solicitada(vs)
            if ch not in mapa_sol:
                mapa_sol[ch] = nm_ac

        # Vacinas pedidas na coluna K ('Imunobiológicos solicitados') da ORIGINAL e retiradas antes do Go.Data
        # Regra confirmada: incluir como 'Negada' na aba acompanhamento APENAS vacinas listadas na coluna K
        # (não puxar vacinas extras que constem somente na prescrição médica).
        car_txt = normalizar_carimbo(rp[idx_car])
        nome_pac = rp[idx_nome].strip()
        chave_pac = (car_txt, normalizar_texto(nome_pac))
        txt_vac_orig = vac_orig_por_chave.get(chave_pac) or vac_orig_por_linha.get(nl, "")
        mapa_orig = _extrair_vacinas_original(txt_vac_orig)

        retiradas_pre: dict[str, str] = {}
        for ch, nm_ac in mapa_orig.items():
            if ch not in mapa_sol and ch not in mapa_apraz:
                retiradas_pre[ch] = nm_ac

        conf_vac = ""
        tipo_cls = "OUTRO"
        if eh_aprazado:
            cont["aprazado"] += 1
            tipo_cls = "APRAZADO"
            if not mapa_apraz:
                conf_vac = "REVISAR - Nenhum imunobiológico aprazado no Go.Data"
                cont["aprazado_parcial"] += 1
                alertas_parcial.append(f"L{nl} ({nome_pac}): {conf_vac}")
            else:
                faltaram = [nm for ch, nm in mapa_sol.items() if ch not in mapa_apraz]
                extras = [nm for ch, (nm, _) in mapa_apraz.items() if ch not in mapa_sol]
                if not faltaram and not extras:
                    conf_vac = "OK - Todas aprazadas"
                    cont["aprazado_ok"] += 1
                elif faltaram:
                    det = f"PARCIAL - Não aprazada(s): {', '.join(faltaram)}"
                    if extras:
                        det += f" | Extra(s): {', '.join(extras)}"
                    conf_vac = det
                    cont["aprazado_parcial"] += 1
                    alertas_parcial.append(f"L{nl} ({nome_pac}): {conf_vac}")
                else:
                    conf_vac = f"OK (+ extra: {', '.join(extras)})"
                    cont["aprazado_ok"] += 1
            if retiradas_pre:
                conf_vac += f" | Negada pré-Go.Data: {', '.join(retiradas_pre.values())}"
        elif eh_negado:
            cont["negado"] += 1
            tipo_cls = "NEGADO"
            if retiradas_pre:
                conf_vac = f"Negada pré-Go.Data: {', '.join(retiradas_pre.values())}"
        elif eh_pendente:
            cont["pendente"] += 1
            tipo_cls = "PENDENTE"
            if retiradas_pre:
                conf_vac = f"Retirada pré-Go.Data: {', '.join(retiradas_pre.values())}"
        elif eh_obito:
            cont["obito"] += 1
            tipo_cls = "OBITO"
        else:
            cont["outro"] += 1

        resultados_cod.append((nl, [cls_lbl, resp_aval, data_aval, obs_aval, txt_apraz, conf_vac], tipo_cls))

        # Repassar para aba 'acompanhamento' APENAS os casos Aprazado ou Negado
        if eh_aprazado or eh_negado:
            if retiradas_pre:
                resumo_retiradas_pre.append(f"L{nl} ({nome_pac}): {', '.join(retiradas_pre.values())}")

            slots: list[tuple[str, str, str]] = []  # (vacina_nome, dose, status_vacina)
            if eh_aprazado:
                for ch, (nm_ac, doses_ord) in mapa_apraz.items():
                    dose_p = doses_ord[0] if doses_ord else ("DU" if ch in CHAVES_DOSE_UNICA else "D1")
                    if dose_p and dose_p not in DOSES_VALIDAS_ACOMP:
                        dose_p = "REF"
                    # Conforme exemplos da aba 'acompanhamento': vacina aprazada deixa STATUS DA VACINA em branco
                    slots.append((nm_ac, dose_p, ""))
                # Vacina enviada ao Go.Data que ficou de fora no aprazamento -> Negada
                for ch, nm_ac in mapa_sol.items():
                    if ch not in mapa_apraz:
                        dose_n = "DU" if ch in CHAVES_DOSE_UNICA else "D1"
                        slots.append((nm_ac, dose_n, "Negada"))
            else:
                # Caso Negado: todas as vacinas enviadas ao Go.Data entram como Negada
                for ch, nm_ac in mapa_sol.items():
                    dose_n = "DU" if ch in CHAVES_DOSE_UNICA else "D1"
                    slots.append((nm_ac, dose_n, "Negada"))

            # Vacinas solicitadas na coluna K ('Imunobiológicos solicitados') da ORIGINAL e retiradas antes do Go.Data -> Negada
            for ch, nm_ac in retiradas_pre.items():
                dose_n = "DU" if ch in CHAVES_DOSE_UNICA else "D1"
                slots.append((nm_ac, dose_n, "Negada"))

            if len(slots) > num_slots_ac:
                exced = ", ".join(s[0] for s in slots[num_slots_ac:])
                alertas_excesso_slots.append(
                    f"L{nl} ({nome_pac}): {len(slots)} vacinas (limite de {num_slots_ac} slots) — excedente: {exced}"
                )

            if chave_pac in ac_existentes:
                cont["ja_no_acomp"] += 1
                ln_ex, row_ex = ac_existentes[chave_pac]
                evoluido_ex = normalizar_texto(row_ex[4]) == "true"
                feito_por_ex = row_ex[5].strip()
                # Se solicitado reprocessamento explícito (--reprocessar-paciente), refaz todos os slots de vacina
                if alvo_reproc:
                    for s_i, (col_v, col_d, col_s, col_n) in enumerate(slots_layout):
                        if s_i < len(slots):
                            v_nm, v_dose, v_st = slots[s_i]
                        else:
                            v_nm, v_dose, v_st = "", "", ""
                        rng_slot = f"{rowcol_to_a1(ln_ex, col_v + 1)}:{rowcol_to_a1(ln_ex, col_s + 1)}"
                        updates_ac_existentes.append({"range": rng_slot, "values": [[v_nm, v_dose, v_st]]})
                        row_ex[col_v] = v_nm
                        row_ex[col_d] = v_dose
                        row_ex[col_s] = v_st
                    cont["complementados_acomp"] += 1
                elif retiradas_pre and not evoluido_ex and not feito_por_ex:
                    chaves_na_linha: set[str] = set()
                    slots_livres: list[tuple[int, int, int, int | None]] = []
                    for sl_cols in slots_layout:
                        v_ex = row_ex[sl_cols[0]].strip()
                        if v_ex:
                            chaves_na_linha.add(canonizar_vacina_solicitada(v_ex)[0])
                        else:
                            slots_livres.append(sl_cols)
                    faltantes_pre = [
                        (nm_ac, "DU" if ch in CHAVES_DOSE_UNICA else "D1", "Negada")
                        for ch, nm_ac in retiradas_pre.items()
                        if ch not in chaves_na_linha
                    ]
                    if faltantes_pre and slots_livres:
                        for (v_nm, v_dose, v_st), (col_v, col_d, col_s, _col_n) in zip(faltantes_pre, slots_livres):
                            rng_slot = f"{rowcol_to_a1(ln_ex, col_v + 1)}:{rowcol_to_a1(ln_ex, col_s + 1)}"
                            updates_ac_existentes.append({"range": rng_slot, "values": [[v_nm, v_dose, v_st]]})
                            row_ex[col_v] = v_nm
                            row_ex[col_d] = v_dose
                            row_ex[col_s] = v_st
                        cont["complementados_acomp"] += 1
                continue

            cs_curto = _encurtar_cs(rp[idx_cs], cs_curto_por_linha.get(nl, ""))
            linha_ac: list[object] = [""] * largura_ac
            linha_ac[0] = car_txt
            linha_ac[1] = nome_pac
            linha_ac[2] = rp[idx_dn].strip()
            linha_ac[3] = cs_curto
            linha_ac[4] = False  # Col E: EVOLUÍDO (checkbox FALSE)
            linha_ac[5] = ""     # Col F: Feito por
            for idx_slot, (col_v, col_d, col_s, col_n) in enumerate(slots_layout):
                if idx_slot < len(slots):
                    v_nm, v_dose, v_st = slots[idx_slot]
                    linha_ac[col_v] = v_nm
                    linha_ac[col_d] = v_dose
                    linha_ac[col_s] = v_st
                    if col_n is not None:
                        linha_ac[col_n] = ""

            novas_linhas_ac.append(linha_ac)
            ln_nova_ac = ultima_linha_ac + len(novas_linhas_ac)
            row_nova_str = [str(x) for x in linha_ac]
            ac_existentes[chave_pac] = (ln_nova_ac, row_nova_str)
            linhas_ac_por_num[ln_nova_ac] = row_nova_str
            cont["novos_no_acomp"] += 1

    celulas_pneumo_menor5 = _coletar_celulas_pneumo20_menor_5(linhas_ac_por_num, slots_layout=slots_layout)

    print("\n=== RESUMO DA CONFERÊNCIA NO GO.DATA ===")
    print(
        f"Casos pendentes consultados: {cont['consultados']} | Já classificados preservados (não sobrescritos): {pulados_ja_classificados} | "
        f"Duplicados/mesclados (ativos em outra linha): {cont['duplicado_mesclado']} | "
        f"Não localizados: {cont['nao_encontrados_gd']}\n"
        f"  - AGUARDANDO ANÁLISE:      {cont['aguardando']}\n"
        f"  - Aprazado:                {cont['aprazado']} (OK={cont['aprazado_ok']} | Parcial/Revisar={cont['aprazado_parcial']})\n"
        f"  - Negado:                  {cont['negado']}\n"
        f"  - Pendente de informações: {cont['pendente']}\n"
        f"  - Óbito:                   {cont['obito']}\n"
        f"Aba '{ws_ac.title}' ({num_slots_ac} slots de vacina): já existentes={cont['ja_no_acomp']} "
        f"(atualizados/complementados={cont['complementados_acomp']}) | novos a repassar={cont['novos_no_acomp']}"
    )
    if resumo_retiradas_pre:
        print("\n[INFO] Vacinas da coluna K retiradas na codificação (incluídas como 'Negada' em acompanhamento):")
        for r_pre in resumo_retiradas_pre:
            print(" ", r_pre)
    if alertas_parcial:
        print("\n[ALERTA] Casos Aprazados com divergência nas vacinas:")
        for a in alertas_parcial:
            print(" ", a)
    if alertas_excesso_slots:
        print(f"\n[ALERTA] Casos com mais de {num_slots_ac} vacinas (verificar manualmente):")
        for ex in alertas_excesso_slots:
            print(" ", ex)
    if duplicados_mesclados_det:
        print("\n[INFO] Casos duplicados/mesclados com registro ativo em outra linha:")
        for dm in duplicados_mesclados_det:
            print(" ", dm)
    if celulas_pneumo_menor5:
        print("\n[INFO] Destaque rosa bebê — Pneumo 20 em crianças < 5 anos (aba 'acompanhamento'):")
        for ln_r, col0_r, nm_r, id_r, vac_r in celulas_pneumo_menor5:
            print(f"  L{ln_r} ({nm_r} | {id_r} ano(s) | célula {rowcol_to_a1(ln_r, col0_r + 1)}: {vac_r})")
    if nao_localizados_det:
        print("\n[AVISO] Casos não localizados no Go.Data (excluídos/mesclados):")
        for nl_d in nao_localizados_det:
            print(" ", nl_d)

    if dry_run:
        print("\n[DRY-RUN] Nenhuma alteração foi gravada nas planilhas.")
        if novas_linhas_ac:
            print("Amostra para aba 'Acompanhamento' (primeiras 5):")
            for am in novas_linhas_ac[:5]:
                print(" ", am[:14])
        return

    # 1. Gravar colunas X..AC na aba CODIFICADO
    mapa_cols = _garantir_colunas_avaliacao(sh_trab, ws_cod, hdr_c)
    col_ini_1b = mapa_cols[COL_CLASSIFICACAO]
    col_fim_1b = mapa_cols[COL_CONF_VAC]

    updates_cod = []
    reqs_cor = []
    for nl, vals6, tipo_cls in resultados_cod:
        rng = f"{rowcol_to_a1(nl, col_ini_1b)}:{rowcol_to_a1(nl, col_fim_1b)}"
        updates_cod.append({"range": rng, "values": [vals6]})

        # Cor suave na coluna CLASSIFICAÇÃO GO.DATA
        cor = None
        if tipo_cls == "APRAZADO":
            cor = {"red": 0.90, "green": 0.97, "blue": 0.91}
        elif tipo_cls in ("NEGADO", "OBITO"):
            cor = {"red": 0.99, "green": 0.89, "blue": 0.89}
        elif tipo_cls == "PENDENTE":
            cor = {"red": 1.0, "green": 0.96, "blue": 0.82}
        elif tipo_cls in ("NAO_LOC", "DUPLICADO"):
            cor = {"red": 0.93, "green": 0.93, "blue": 0.95}
        if cor:
            reqs_cor.append({
                "repeatCell": {
                    "range": {
                        "sheetId": ws_cod.id,
                        "startRowIndex": nl - 1,
                        "endRowIndex": nl,
                        "startColumnIndex": col_ini_1b - 1,
                        "endColumnIndex": col_ini_1b,
                    },
                    "cell": {"userEnteredFormat": {"backgroundColor": cor}},
                    "fields": "userEnteredFormat.backgroundColor",
                }
            })

        # Destaque se conferência de vacinas for PARCIAL ou REVISAR
        if vals6[5].startswith(("PARCIAL", "REVISAR")):
            reqs_cor.append({
                "repeatCell": {
                    "range": {
                        "sheetId": ws_cod.id,
                        "startRowIndex": nl - 1,
                        "endRowIndex": nl,
                        "startColumnIndex": col_fim_1b - 1,
                        "endColumnIndex": col_fim_1b,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 1.0, "green": 0.92, "blue": 0.80},
                            "textFormat": {"bold": True, "foregroundColor": {"red": 0.72, "green": 0.11, "blue": 0.11}},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)",
                }
            })

    if updates_cod:
        ws_cod.batch_update(updates_cod, value_input_option="RAW")
    if reqs_cor:
        sh_trab.batch_update({"requests": reqs_cor})
    print(f"[OK] Aba '{ABA_CODIFICADO}' atualizada ({len(updates_cod)} linha(s) com avaliação do Go.Data).")

    # 2. Complementar linhas já existentes (sem duplicar) e anexar novos Aprazados/Negados em 'acompanhamento'
    if updates_ac_existentes:
        ws_ac.batch_update(updates_ac_existentes, value_input_option="USER_ENTERED")
        print(
            f"[OK] Aba '{ws_ac.title}': {cont['complementados_acomp']} caso(s) já existente(s) "
            f"complementado(s) com vacina(s) negada(s) pré-Go.Data (sem duplicar)."
        )

    if novas_linhas_ac:
        linha_ini_ac = ultima_linha_ac + 1
        for offset, linha_ac in enumerate(novas_linhas_ac):
            ln_dest = linha_ini_ac + offset
            linha_ac[idx_mes_ac] = f"=MONTH(A{ln_dest})"

        linhas_nec = linha_ini_ac + len(novas_linhas_ac) + 20
        if ws_ac.row_count < linhas_nec or ws_ac.col_count < largura_ac:
            ws_ac.resize(rows=max(ws_ac.row_count, linhas_nec), cols=max(ws_ac.col_count, largura_ac))

        ws_ac.update(
            range_name=f"A{linha_ini_ac}",
            values=novas_linhas_ac,
            value_input_option="USER_ENTERED",
        )
        linha_fim_ac = linha_ini_ac + len(novas_linhas_ac) - 1
        print(
            f"[OK] Aba '{ws_ac.title}' atualizada: "
            f"{len(novas_linhas_ac)} caso(s) anexado(s) em L{linha_ini_ac}..L{linha_fim_ac}!"
        )
    elif not updates_ac_existentes:
        print(f"[OK] Aba '{ws_ac.title}' já continha todos os casos aprazados e negados.")

    # 3. Destacar em rosa bebê a célula da vacina 'Pneumo 20' para crianças menores de 5 anos (existentes + novas)
    if celulas_pneumo_menor5:
        reqs_rosa = [
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws_ac.id,
                        "startRowIndex": ln_r - 1,
                        "endRowIndex": ln_r,
                        "startColumnIndex": col0_r,
                        "endColumnIndex": col0_r + 1,
                    },
                    "cell": {"userEnteredFormat": {"backgroundColor": COR_ROSA_BEBE}},
                    "fields": "userEnteredFormat.backgroundColor",
                }
            }
            for ln_r, col0_r, _nm_r, _id_r, _vac_r in celulas_pneumo_menor5
        ]
        sh_trab.batch_update({"requests": reqs_rosa})
        print(
            f"[OK] Aba '{ws_ac.title}': {len(celulas_pneumo_menor5)} célula(s) 'Pneumo 20' "
            f"de criança(s) < 5 anos destacada(s) em rosa bebê."
        )


def main():
    parser = argparse.ArgumentParser(
        description="Confere avaliações no Go.Data (somente pendentes/AGUARDANDO ANÁLISE), atualiza CODIFICADO e repassa Aprazados/Negados à aba Acompanhamento."
    )
    parser.add_argument("--dry-run", action="store_true", help="Simula sem gravar nas planilhas.")
    parser.add_argument(
        "--reprocessar-paciente",
        default="",
        help="Reprocessa explicitamente apenas um paciente específico (por nome) na CODIFICADO e na aba acompanhamento.",
    )
    args = parser.parse_args()
    conferir_avaliacoes_godata(dry_run=args.dry_run, reprocessar_paciente=args.reprocessar_paciente)


if __name__ == "__main__":
    main()
