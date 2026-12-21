"""
Triagem e Codificação de Solicitações CRIE (Planilha -> Aba CODIFICADO)
========================================================================
Este projeto é exclusivo para TRIAGEM antes da digitação no Go.Data:
  1. Lê as listas oficiais do Go.Data (SOMENTE LEITURA — nunca cria/altera casos no Go.Data).
  2. Lê a aba ORIGINAL da planilha no Google Sheets.
  3. Mantém todos os processos de conferência e validação:
     - Codificação de `CS responsável pela solicitação`, `Indicação clínica` e
       `Imunobiológicos solicitados` exatamente com os textos oficiais do Go.Data.
     - Trava rígida: mantém apenas vacinas equivalentes existentes na lista suspensa
       da indicação selecionada no Go.Data.
     - Cruzamento da indicação clínica da aba ORIGINAL com a prescrição em anexo.
     - Conferência de nome do paciente na caderneta e na prescrição.
     - Médico/CRM parcialmente ilegível ou cortado PODE PASSAR; bloqueia apenas se AUSENTE.
     - Usuário de PrEP (categoria 60) com assinatura de enfermeiro (COREN) PODE PASSAR,
       mesmo usando apenas a receita/formulário do medicamento (não exige vacina descrita).
     - TARV (HIV) e todas as demais indicações (fora de PrEP) EXIGEM prescrição médica (CRM);
       assinatura de enfermeiro (COREN) fora de PrEP BLOQUEIA.
     - Caderneta e prescrição válidas porém anexadas trocadas PODEM PASSAR e têm os links
       reorganizados automaticamente na aba CODIFICADO para digitação correta no Go.Data.
     - Vacina Hepatite A NÃO exige resultado de exame anti-HAV junto.
     - Solicitação de Pneumocócica 20 (VPC20): avaliar a caderneta vacinal; se constar
       2 ou mais doses aplicadas de Pneumocócica 23 (VPP23), BARRAR a digitação no Go.Data
       por ausência de critério (`pneumo23_doses >= 2`).
     - Paciente com 85 anos ou mais (`idade >= 85`) solicitando APENAS Pneumocócica 20 (VPC20),
       independentemente da indicação clínica: BARRAR como NEGADO/PENDÊNCIA (não precisa
       solicitar via este formulário).
  4. Grava a aba CODIFICADO em modo INCREMENTAL (preserva todas as linhas já codificadas,
     a ordem de inclusão, `STATUS ROBÔ` e `SEGUNDA TRIAGEM`):
     - Mantém a coluna marcadora `STATUS TRIAGEM` na aba ORIGINAL (coluna T).
     - Linhas já marcadas na ORIGINAL são ignoradas automaticamente.
     - Apenas linhas novas (sem marcador) são triadas, anexadas ao final da aba CODIFICADO
       com as 19 colunas padrão (A–S) + `RELATÓRIO DE TRIAGEM / PENDÊNCIAS` (coluna T),
       e imediatamente marcadas na aba ORIGINAL como `Codificado - DD/MM/AAAA HH:MM`.

Uso:
  python triagem_planilha.py                    # Codifica apenas linhas novas da ORIGINAL -> final da CODIFICADO
  python triagem_planilha.py --dry-run          # Apenas simula e exibe resumo (não grava no Sheets)
  python triagem_planilha.py --marcar-existentes # Marca na ORIGINAL as linhas que já estão na CODIFICADO
  python triagem_planilha.py --atualizar-godata # Atualiza o cache local das listas oficiais do Go.Data
"""

import argparse
import base64
from datetime import datetime
import difflib
import io
import json
import os
import re
import subprocess
import tempfile
import unicodedata
import urllib.request

import gspread
from gspread.utils import rowcol_to_a1
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None
try:
    from PIL import Image, ImageOps
except Exception:
    Image = None
    ImageOps = None

from env_loader import carregar_env

carregar_env()

# === CONFIGURAÇÕES DO PROJETO DE TRIAGEM ===
SPREADSHEET_ID = (
    os.environ.get("SPREADSHEET_TRABALHO_ID", "").strip()
    or os.environ.get("SPREADSHEET_ID", "").strip()
)
ABA_ORIGINAL = os.environ.get("ABA_ORIGINAL", "ORIGINAL").strip()
ABA_CODIFICADO = os.environ.get("ABA_CODIFICADO", "CODIFICADO").strip()
COLUNA_RELATORIO_FINAL = "RELATÓRIO DE TRIAGEM / PENDÊNCIAS"
COLUNA_MARCADOR_ORIGINAL = "STATUS TRIAGEM"
MARCADOR_CODIFICADO = "Codificado"

ARQUIVO_CREDENCIAIS = os.environ.get("GOOGLE_CREDENTIALS_FILE", "credenciais.json").strip()
ARQUIVO_CACHE_GODATA = "godata_listas_cache.json"
ARQUIVO_AUDITORIA_ANEXOS = "auditoria_anexos.json"
PASTA_ANEXOS_TRIAGEM = os.path.join("anexos_temp", "triagem")

GODATA_API_BASE = os.environ.get("GODATA_API_BASE", "https://godata.saude.sc.gov.br/api").strip()
GODATA_USER = os.environ.get("GODATA_USER", "").strip()
GODATA_PASS = os.environ.get("GODATA_PASS", "").strip()


def normalizar_texto(texto: object) -> str:
    if not texto:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(ch for ch in sem_acento if not unicodedata.combining(ch))
    return " ".join(sem_acento.lower().split()).strip()


def eh_indicacao_prep(ind_nums: list[int] | None, texto_bruto: str = "") -> bool:
    if ind_nums and 60 in ind_nums:
        return True
    t = normalizar_texto(texto_bruto)
    return any(k in t for k in ("prep", "profilaxia pre-exposicao", "profilaxia pre exposicao", "z20.6", "z206"))


def _solicita_apenas_covid(imuno_orig: str, imuno_cod: str = "") -> bool:
    """Retorna True se o pedido solicitar exclusivamente vacina COVID-19."""
    cod_limpo = str(imuno_cod or "").strip()
    if cod_limpo and not cod_limpo.startswith("["):
        itens_cod = [x.strip() for x in cod_limpo.split(";") if x.strip()]
        if itens_cod:
            return len(itens_cod) == 1 and "covid" in normalizar_texto(itens_cod[0])
    txt = re.sub(r"\([^)]*obrigat[oó]rio[^)]*\)", "", str(imuno_orig or ""), flags=re.I).strip()
    itens_orig = [p.strip() for p in re.split(r"[,;\n]+", txt) if p.strip()]
    if not itens_orig:
        return False
    return all("covid" in normalizar_texto(it) for it in itens_orig)


def eh_covid_crianca_5_11_cat59(
    ind_nums: list[int] | None,
    imuno_orig: str = "",
    imuno_cod: str = "",
    idade_anos: int | None = None,
) -> bool:
    """
    Retorna True EXCLUSIVAMENTE para a indicação (59) Crianças de 5 a 11 anos
    solicitando 'vacina COVID-19' (único indicador que aceita 2 cadernetas sem pedido médico).
    """
    if not ind_nums or ind_nums != [59]:
        return False
    if idade_anos is not None and not (5 <= idade_anos <= 11):
        return False
    alvo = normalizar_texto(imuno_cod) or normalizar_texto(imuno_orig)
    return "covid" in alvo


def eh_solicitante_enfermeiro(med_planilha: str, esp_planilha: str, aud_linha: dict | None) -> bool:
    if aud_linha and aud_linha.get("profissional_enfermeiro") is True:
        return True
    blob = normalizar_texto(
        " ".join([
            med_planilha or "",
            esp_planilha or "",
            (aud_linha or {}).get("presc_medico_crm_lido", ""),
        ])
    )
    return any(k in blob for k in ("coren", "enferm", "enf ", "enf.", "eesf"))


def obter_credenciais():
    escopos = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    return Credentials.from_service_account_file(ARQUIVO_CREDENCIAIS, scopes=escopos)


def extrair_id_drive(link: str) -> str | None:
    if not link:
        return None
    m = re.search(r"(?:/file/d/|[?&]id=|/d/)([a-zA-Z0-9_-]+)", str(link).strip())
    return m.group(1) if m else None


# === 1. LEITURA SOMENTE-LEITURA DAS LISTAS OFICIAIS DO GO.DATA ===
def carregar_listas_godata(forcar_atualizacao: bool = False) -> dict:
    if not forcar_atualizacao and os.path.exists(ARQUIVO_CACHE_GODATA):
        with open(ARQUIVO_CACHE_GODATA, "r", encoding="utf-8") as f:
            return json.load(f)

    print("Consultando listas oficiais do Go.Data (somente leitura)...")
    login_payload = json.dumps({"email": GODATA_USER, "password": GODATA_PASS}).encode("utf-8")
    req_login = urllib.request.Request(
        f"{GODATA_API_BASE}/users/login",
        data=login_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req_login, timeout=30) as resp:
        token = json.loads(resp.read().decode("utf-8"))["id"]

    def api_get(path: str):
        req = urllib.request.Request(
            f"{GODATA_API_BASE}{path}",
            headers={"Authorization": token},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))

    outbreaks = api_get("/outbreaks")
    lang_data = api_get("/languages/portuguese_pt/language-tokens")
    pt = {t["token"]: t["translation"] for t in lang_data.get("tokens", [])}

    def tr(tok: str | None) -> str:
        return pt.get(tok, tok) if tok else ""

    unidades_floripa: list[str] = []
    indicacoes_mapa: list[dict] = []

    def percorrer(perguntas: list[dict]):
        for item in perguntas:
            var = item.get("variable") or ""
            ans = item.get("answers") or []
            if "florianopolis" in var.lower() and "sala_de_vacina" in var.lower():
                for a in ans:
                    lbl = tr(a.get("label")).strip()
                    if lbl and lbl not in unidades_floripa:
                        unidades_floripa.append(lbl)
            if "categoria_s_da_indicacao_clinica" in var.lower():
                for a in ans:
                    ind_lbl = " ".join(tr(a.get("label")).replace("\n", " ").split()).strip()
                    subquestions = []
                    for sq in (a.get("additionalQuestions") or []):
                        opts = [tr(oa.get("label")).strip() for oa in (sq.get("answers") or [])]
                        subquestions.append({
                            "var": sq.get("variable") or "",
                            "text": tr(sq.get("text")),
                            "options": opts,
                        })
                    indicacoes_mapa.append({
                        "value": a.get("value"),
                        "label": ind_lbl,
                        "subquestions": subquestions,
                    })
            for a in ans:
                sub = a.get("additionalQuestions") or []
                if sub:
                    percorrer(sub)

    percorrer(outbreaks[0].get("caseInvestigationTemplate") or [])
    dados = {
        "unidades_florianopolis": unidades_floripa,
        "indicacoes_mapa": indicacoes_mapa,
    }
    with open(ARQUIVO_CACHE_GODATA, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    print(f"  [OK] Cache atualizado: {len(unidades_floripa)} unidades e {len(indicacoes_mapa)} indicações clínicas.")
    return dados


def montar_indices_godata(gd: dict) -> tuple[list[str], dict[int, str], dict[int, list[str]]]:
    unidades = gd["unidades_florianopolis"]
    ind_by_num: dict[int, str] = {}
    imunos_by_num: dict[int, list[str]] = {}
    for im in gd["indicacoes_mapa"]:
        lbl = " ".join(im["label"].replace("\n", " ").split()).strip()
        m = re.match(r"^\((\d+)\)", lbl)
        if m:
            num = int(m.group(1))
            ind_by_num[num] = lbl
            opts: list[str] = []
            for sq in im["subquestions"]:
                for o in sq["options"]:
                    o_clean = o.strip()
                    if o_clean and o_clean not in opts:
                        opts.append(o_clean)
            imunos_by_num[num] = opts
    return unidades, ind_by_num, imunos_by_num


# === 2. CODIFICAÇÃO DE UNIDADE, INDICAÇÃO CLÍNICA E IMUNOBIOLÓGICOS ===
def resolver_unidade(cs_orig: str, unidades_gd: list[str]) -> tuple[str, list[str]]:
    c = str(cs_orig or "").strip()
    cn = normalizar_texto(c)
    for u in unidades_gd:
        un = normalizar_texto(u)
        sem_cod = re.sub(r"^\d+-\s*", "", un)
        sem_cs = re.sub(r"^cs\s+", "", sem_cod)
        if cn == sem_cod or cn == sem_cs:
            return u, []
    return (
        f"[REVISAR] {c} (não consta na lista de Florianópolis do Go.Data)",
        [f"[Unidade] '{c}' não consta nas {len(unidades_gd)} salas de vacina de Florianópolis no Go.Data"],
    )


def _cita_asma_ou_j45(texto: object) -> bool:
    t = normalizar_texto(texto)
    return bool(t and (re.search(r"\bj\s*[\.\-]?\s*45", t) or "asma" in t))


def _extrair_ig_e_peso_prescricao(texto: str) -> dict:
    """
    Extrai Idade Gestacional (semanas/dias) e Peso ao Nascimento (gramas) descritos na prescrição.
    Critério Hexa para RN prematuro: < 33 semanas (até 32 semanas e 6 dias) OU < 1500g.
    """
    t = normalizar_texto(texto)
    ig_sem: int | None = None
    ig_dias: int = 0
    ig_txt = ""
    peso_g: int | None = None
    peso_txt = ""

    if not t:
        return {
            "ig_sem": None, "ig_dias": 0, "ig_txt": "",
            "peso_g": None, "peso_txt": "",
        }

    # 1. Idade Gestacional: 32s6d, 32+6, 32 6/7, 24s1d, 31 semanas, IG 29s, 32 sem e 4 dias, IG: 31
    for pat_ig in (
        r"(?:\big[n]?\b|\bidade\s+gestacional\b)?\s*[:=\-]?\s*(\d{2})\s*s(?:em\.?)?\s*(?:e\s*)?(\d)\s*d?\b",
        r"(?:\big[n]?\b|\bidade\s+gestacional\b)?\s*[:=\-]?\s*(\d{2})\s*\+\s*(\d)\s*(?:s|sem\w*)?\b",
        r"(?:\big[n]?\b|\bidade\s+gestacional\b)?\s*[:=\-]?\s*(\d{2})\s+(\d)\s*/\s*7\b",
        r"(?:\big[n]?\b|\bidade\s+gestacional\b)?\s*[:=\-]?\s*(\d{2})\s*(?:semanas?|sem\.?)(?:\s*(?:e\s*)?(\d)\s*(?:dias?|d\b))?",
        r"(?:\big[n]?\b|\bidade\s+gestacional\b)\s*[:=\-]?\s*(\d{2})\s*s?\b",
        r"prematur\w*[^0-9]{0,18}(\d{2})\s*s\b",
    ):
        m = re.search(pat_ig, t)
        if m:
            s_val = int(m.group(1))
            d_val = int(m.group(2)) if (m.lastindex and m.lastindex >= 2 and m.group(2)) else 0
            if 20 <= s_val <= 42 and 0 <= d_val <= 6:
                ig_sem = s_val
                ig_dias = d_val
                ig_txt = f"{s_val}s{d_val}d" if m.lastindex and m.lastindex >= 2 and m.group(2) else f"{s_val} semanas"
                break

    # 2. Peso ao nascimento: 570g, 1.450g, 1450 gramas, 1,35 kg, PN 1200g, P.N.: 980g, Peso ao nascer: 1380g
    for pat_kg in (
        r"(?:p\.?\s*n\.?|peso(?:\s+(?:ao\s+|de\s+)?nasc\w*)?)?\s*[:=\-]?\s*(\d{1}[,\.]\d{1,3})\s*kg\b",
        r"(?:p\.?\s*n\.?|peso(?:\s+(?:ao\s+|de\s+)?nasc\w*)?)\s*[:=\-]?\s*(\d{1}[,\.]\d{2,3})\b",
    ):
        m = re.search(pat_kg, t)
        if m:
            val_kg = float(m.group(1).replace(",", "."))
            g_val = int(round(val_kg * 1000))
            if 300 <= g_val <= 5500:
                peso_g = g_val
                peso_txt = f"{g_val}g"
                break

    if peso_g is None:
        for pat_g in (
            r"(?:p\.?\s*n\.?|peso(?:\s+(?:ao\s+|de\s+)?nasc\w*)?)?\s*[:=\-]?\s*(\d{1}\.\d{3}|\d{3,4})\s*(?:g|gr|gramas?)\b",
            r"(?:p\.?\s*n\.?|peso(?:\s+(?:ao\s+|de\s+)?nasc\w*)?)\s*[:=\-]?\s*(\d{1}\.\d{3}|\d{3,4})\b",
        ):
            m = re.search(pat_g, t)
            if m:
                g_val = int(m.group(1).replace(".", ""))
                if 300 <= g_val <= 5500:
                    peso_g = g_val
                    peso_txt = f"{g_val}g"
                    break

    return {
        "ig_sem": ig_sem,
        "ig_dias": ig_dias,
        "ig_txt": ig_txt,
        "peso_g": peso_g,
        "peso_txt": peso_txt,
    }


def _tem_ig_ou_peso_prematuro_valido(texto: str) -> bool:
    info = _extrair_ig_e_peso_prescricao(texto)
    return (info["ig_sem"] is not None and info["ig_sem"] < 33) or (
        info["peso_g"] is not None and info["peso_g"] < 1500
    )


def _chave_e_rotulo_vacina_triagem(nome_vac: str) -> tuple[str, str]:
    t = normalizar_texto(nome_vac)
    t = re.sub(r"pneu[mn]0", "pneumo", t)
    # Verificar vacinas combinadas/específicas ANTES dos componentes isolados (ex.: Hexa contém DTPa/Hib/HB/VIP)
    if "hexa" in t:
        return "hexa", "Hexa acelular"
    if "imunoglobulina" in t and "hepatite b" in t:
        return "ighahb", "Imunoglobulina anti-hepatite B (IGHAHB)"
    if "imunoglobulina" in t and "varicela" in t:
        return "ighavz", "Imunoglobulina anti-varicela (IGHAVZ)"
    if "imunoglobulina" in t and "tetan" in t:
        return "ighat", "Imunoglobulina antitetânica (IGHAT)"
    if _eh_item_pneumo(t):
        return "vpc20", "Pneumocócica 20 (VPC20)"
    if "hepatite a" in t or re.search(r"\bha\b", t):
        return "ha", "Hepatite A (HA)"
    if "hepatite b" in t or re.search(r"\bhb\b", t):
        return "hb", "Hepatite B (HB)"
    if "hpv" in t:
        return "hpv", "HPV4"
    if "haemophilus" in t or "hemophilus" in t or re.search(r"\bhib\b", t):
        return "hib", "Hib"
    if "acwy" in t:
        return "menacwy", "Meningo ACWY"
    if "meningococica c" in t or "meningo c" in t or "menc" in t:
        return "menc", "Meningo C"
    if "varicela" in t or "(vz)" in t:
        return "vz", "Varicela (VZ)"
    if "tipo adulto" in t or "(dtpa)" in t and "adulto" in t:
        return "dtpa_adulto", "dTpa (adulto)"
    if "dtpa" in t or "pertussis acelular" in t:
        return "dtpa_inf", "DTPa"
    if re.search(r"\bdtp\b", t):
        return "dtp", "DTP"
    if re.search(r"\bdt\b", t):
        return "dt", "DT infantil"
    if "poliomielite" in t or "(vip)" in t:
        return "vip", "VIP"
    if "triplice viral" in t or "sarampo" in t or re.search(r"\bvtv\b", t):
        return "scr", "Tríplice Viral (SCR)"
    if "febre amarela" in t:
        return "fa", "Febre Amarela"
    if "influenza" in t:
        return "inf3", "Influenza"
    if "covid" in t:
        return "covid", "COVID-19"
    if "mpox" in t or "monkey" in t or "m pox" in t:
        return "mpox", "MPOX"
    return t, nome_vac.strip()


def _vacina_presente_na_prescricao(chave: str, texto_presc: str) -> bool:
    tn = normalizar_texto(texto_presc)
    if not tn:
        return False
    # Corrige confusão comum de OCR '0' no lugar de 'o' (ex.: 'pneum020' -> 'pneumo20')
    tn = re.sub(r"pneu[mn]0", "pneumo", tn)
    tn = re.sub(r"mening0", "meningo", tn)

    if chave == "vpc20":
        return _eh_item_pneumo(tn) or bool(re.search(r"\bpneumococ", tn))
    if chave == "ha":
        return bool(re.search(r"\b(hepatite\s*a|hep\.?\s*a|hav|havrix|vaqta)\b", tn)) or bool(
            re.search(r"\bhepatite\s+(?:a\s+e\s+b|b\s+e\s+a)\b", tn)
        )
    if chave == "hb":
        return bool(re.search(r"\b(hepatite\s*b|hep\.?\s*b|hbv|engerix)\b", tn)) or bool(
            re.search(r"\bhepatite\s+(?:a\s+e\s+b|b\s+e\s+a)\b", tn)
        )
    if chave == "hpv":
        return bool(re.search(r"\b(hpv\w*|gardasil|papilomavirus)\b", tn))
    if chave == "hib":
        return bool(re.search(r"\b(hib|haemophilus|hemophilus|hemofilus)\b", tn))
    if chave == "menacwy":
        return bool(re.search(r"\b(acwy|menacwy|menveo|nimenrix|menactra|menquadfi)\b", tn)) or (
            "meningo" in tn and "acwy" in tn
        )
    if chave == "menc":
        return bool(re.search(r"\b(meningo\w*\s*c|menc|menjugate|neisvac)\b", tn))
    if chave == "vz":
        return bool(re.search(r"\b(varicela\w*|catapora|varilrix|varivax|vz)\b", tn))
    if chave == "hexa":
        return bool(re.search(r"\b(hexa\w*|infanrix\s+hexa|hexaxim|dtpa\s*/\s*hib)\b", tn))
    if chave in ("dtpa_adulto", "dtpa_inf"):
        return bool(re.search(r"\b(dtpa|dtp\s*a|triplice\s+bacteriana\s+acelular|pertussis\s+acelular|boostrix|adacel|infanrix)\b", tn))
    if chave == "dtp":
        return bool(re.search(r"\b(dtp|triplice\s+bacteriana)\b", tn))
    if chave == "dt":
        return bool(re.search(r"\b(dt\b|dupla\s+infantil)\b", tn))
    if chave == "vip":
        return bool(re.search(r"\b(vip|poliomielite|polio|salk)\b", tn))
    if chave == "scr":
        return bool(re.search(r"\b(triplice\s+viral|scr|vtv|sarampo|priorix)\b", tn))
    if chave == "fa":
        return bool(re.search(r"\b(febre\s+amarela|amarilica)\b", tn))
    if chave == "inf3":
        return bool(re.search(r"\b(influenza|gripe|h1n1)\b", tn))
    if chave == "covid":
        return bool(re.search(r"\b(covid\w*|sars\s*cov|pfizer|coronavac|moderna|spikevax)\b", tn))
    if chave == "mpox":
        return bool(re.search(r"\b(mpox|monkey\s*pox|m\s*pox|jynneos)\b", tn))
    return chave in tn


def _parece_cabecalho_apenas_ocr(texto: str) -> bool:
    """Detecta quando o OCR só capturou cabeçalho/rodapé da receita e o corpo é manuscrito ilegível."""
    tn = normalizar_texto(texto)
    marcadores_corpo = (
        "solicito", "prescr", "vacin", "atesto", "encaminho", "indico", "indicacao",
        "cid", "posologia", "uso ", "aplicar", "paciente", "diagnostico", "prematur",
        "pneumo", "prevenar", "hexa", "hpv", "hepatite", "varicela", "meningo", "hib", "covid",
    )
    return not any(m in tn for m in marcadores_corpo)


def _conferir_vacinas_na_prescricao(
    imuno_cod: str,
    imuno_orig: str,
    texto_presc: str,
    vacinas_descritas_ia: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """
    Confere se todas as vacinas solicitadas para o Go.Data (ou na ORIGINAL se não codificadas)
    estão descritas na prescrição médica.
    Retorna (todas_presentes, lista_rotulos_faltantes).
    """
    cod_limpo = re.sub(r"^(\[REVISAR[^\]]*\]\s*)+", "", str(imuno_cod or "").strip(), flags=re.I).strip()
    itens: list[str] = []
    if cod_limpo and not cod_limpo.startswith("["):
        itens = [x.strip() for x in cod_limpo.split(";") if x.strip()]
    if not itens:
        txt_o = re.sub(r"\([^)]*obrigat[oó]rio[^)]*\)", "", str(imuno_orig or ""), flags=re.I).strip()
        itens = [p.strip() for p in re.split(r"[,;\n]+", txt_o) if p.strip()]

    if not itens:
        return True, []

    chaves_ia: set[str] = set()
    if vacinas_descritas_ia:
        for v_ia in vacinas_descritas_ia:
            ch_ia, _ = _chave_e_rotulo_vacina_triagem(str(v_ia))
            chaves_ia.add(ch_ia)

    faltantes: list[str] = []
    vistos: set[str] = set()
    for it in itens:
        ch, rot = _chave_e_rotulo_vacina_triagem(it)
        if not ch or ch in vistos:
            continue
        vistos.add(ch)
        ok_txt = _vacina_presente_na_prescricao(ch, texto_presc) if texto_presc else False
        ok_ia = ch in chaves_ia
        if not (ok_txt or ok_ia):
            faltantes.append(rot)
    return (len(faltantes) == 0), faltantes


def _asma_moderada_ou_grave(texto: object) -> bool:
    """Retorna True se o texto descrever explicitamente asma moderada/moderado ou grave (rejeita asma leve ou só asma)."""
    t = normalizar_texto(texto)
    if not t:
        return False
    return bool(
        re.search(r"(?:moderad[ao]s?|graves?|\bmod\.?(?:\s*/\s*grave)?\b)", t)
    )


def _asma_apenas_leve(texto: object) -> bool:
    """Retorna True se o texto indicar apenas asma leve (sem citar moderada/moderado/grave)."""
    t = normalizar_texto(texto)
    return bool(t and re.search(r"\bleves?\b", t) and not _asma_moderada_ou_grave(t))


def classificar_texto_indicacao(
    texto_indicacao: str,
    imuno_orig: str = "",
    idade_anos: int | None = None,
) -> tuple[list[int] | None, str, str]:
    """Retorna (codigos_godata_ou_None, nivel ('OK'|'ATENCAO'|'PENDENCIA'), detalhe)."""
    t = normalizar_texto(texto_indicacao)
    im_norm = normalizar_texto(imuno_orig)

    if not t:
        return None, "PENDENCIA", "[Indicação] Indicação clínica em branco na aba ORIGINAL"

    if re.search(r"\bn87(\.?[0-9])?\b", t) or "colo de utero" in t or "lesao em colo" in t:
        return None, "PENDENCIA", "[Indicação] CID N87 / lesão em colo de útero por HPV sem categoria específica nas 68 opções do Go.Data"
    if "z23.8" in t or "z238" in t:
        return None, "PENDENCIA", "[Indicação] CID Z23.8 genérico (não informa doença de base)"

    if (
        ("prematur" in t and (
            any(k in t for k in ("24s", "570g", "extremo"))
            or re.search(r"\b(2[0-9]|3[0-2])\s*(s|sem|semanas?)(?:\b|\d|d)", t)
            or _tem_ig_ou_peso_prematuro_valido(t)
        ))
        or re.search(r"\bp\s*07\s*[\.\-]?\s*[012]\b", t)
    ):
        return [40], "OK", ""

    if ("q90" in t or "sindrome de down" in t) and "covid" in im_norm:
        return [59], "OK", ""
    if idade_anos is not None and 5 <= idade_anos <= 11 and _solicita_apenas_covid(imuno_orig):
        return [59], "OK", ""
    if "covid" in im_norm and any(k in t for k in ("(59)", "grupo especial", "5 a 11")):
        return [59], "OK", ""
    if "q90" in t:
        return [50], "OK", ""

    if "valvula peritoneal" in t or "derivacao ventriculo" in t or "fistula liquorica" in t:
        return [26], "ATENCAO", "[Indicação] Codificado em (26) Fístula liquórica/DVP devido à válvula peritoneal"

    if any(k in t for k in ("asplenia", "esplenectom")) or ("z90.8" in t and "d58" in t):
        if "z90.8" in t and "d58" in t and "asplenia" not in t and "esplenectom" not in t:
            return [4], "ATENCAO", "[Indicação] CID Z90.8 + D58.0 (esferocitose hereditária / ausência de baço) codificado em (4) Asplenia — confirmar esplenectomia"
        return [4], "OK", ""

    if any(k in t for k in ("prep", "profilaxia pre-exposicao", "profilaxia pre exposicao", "z20.6", "z206")):
        return [60], "OK", ""

    if (
        any(k in t for k in ("tarv", "hiv", "aids", "soropositiv"))
        or re.search(r"\b(b\s*[:\.\-]?\s*2[0-4]|z\s*[:\.\-]?\s*21|r\s*[:\.\-]?\s*75)\b", t)
        or re.search(r"10\s*b\s*[:\.\-]?\s*2[0-4]", t)
    ):
        return [2], "OK", ""

    if "z94" in t or "tx hepatico" in t or "transplante" in t:
        return [49], "OK", ""

    if re.search(r"\bn\s*18", t) or "hemodialise" in t or "insuficiencia renal" in t:
        return [37], "OK", ""

    if "d84" in t or "imunodeficiencia" in t:
        return [33], "OK", ""

    if any(k in t for k in (
        "toculizumabe", "tocilizumabe", "golimumabe", "certolizumabe", "leflunomida",
        "imunossupress", "m32", "k50", "crohn", "m05", "artrite reumatoide",
    )):
        return [55], "OK", ""

    if re.search(r"\b(10)?c(0[0-9]|[1-8][0-9]|9[0-7])(\.?[0-9])?\b", t) or any(
        k in t for k in ("neoplasia", "cancer", "oncologic", "mieloma")
    ):
        if "g40" in t:
            return [22], "ATENCAO", "[Indicação] Cita G40 (epilepsia) e C61 (próstata) — confirmar categoria (22) ou (56)"
        return [56], "OK", ""

    if "wilson" in t or "e 83" in t or "e83" in t or "hepatica" in t or "cirrose" in t:
        return [29], "ATENCAO", "[Indicação] Hepatopatia crônica não-viral codificada em (29) — confirmar enquadramento"

    if re.search(r"\be\s*-?\s*1[0134]", t) or "diabete" in t or re.search(r"\bdm2?\b", t):
        if "reforco" in t:
            return [16], "ATENCAO", "[Indicação] Pedido menciona reforço de 5 anos — conferir caderneta"
        return [16], "OK", ""

    if any(k in t for k in ("p271", "p27.1", "hernia diafragmatica", "doenca pulmonar cronica")):
        return [38], "ATENCAO", "[Indicação] Pneumopatia crônica pediátrica (> 2 anos) codificada em (38)"

    tem_pneumopatia_especifica = bool(
        re.search(r"\bj\s*[\.\-]?\s*(43|44|47|84)", t)
        or any(
            k in t
            for k in ("dpoc", "dbpoc", "enfisema", "bronquiectas", "bronquite cronica", "fibrose pulmonar", "intersticial")
        )
    )
    if tem_pneumopatia_especifica:
        if _cita_asma_ou_j45(t) and _asma_moderada_ou_grave(t):
            return [3], "ATENCAO", "[Indicação] Original cita DPOC e Asma moderada/grave — codificado em (3) Asma"
        return [38], "OK", ""

    if _cita_asma_ou_j45(t):
        if _asma_moderada_ou_grave(t):
            return [3], "OK", ""
        if _asma_apenas_leve(t):
            return (
                None,
                "PENDENCIA",
                "[Indicação/Critério] Asma leve não tem critério — categoria (3) exige descrição explícita de Asma moderada ou grave na prescrição",
            )
        return (
            None,
            "PENDENCIA",
            "[Indicação/Critério] CID J45 / Asma sem especificação de gravidade — categoria (3) exige descrição explícita de Asma moderada ou grave na prescrição (não autorizar asma leve ou só asma)",
        )

    if "pneumopatia" in t:
        return [38], "OK", ""

    if any(k in t for k in ("i20", "i21", "i11", "i25", "125", "i42", "i48", "i50", "i51", "150.0", "150", "q22", "q25", "insuficiencia cardiaca", "cardiopatia")):
        if any(k in t for k in ("150", "125")):
            return [6], "ATENCAO", "[Indicação] CID digitado com '1' no lugar de 'I' na ORIGINAL (confirmado na prescrição)"
        return [6], "OK", ""
    if re.search(r"\bi\s*10\b", t):
        return [6], "PENDENCIA", "[Indicação] CID I10 (HAS isolada) — categoria (6) exige hipertensão com comorbidade"

    if "g40" in t or "epilepsia" in t:
        return [22], "ATENCAO", "[Indicação] CID G40 (epilepsia) codificado em (22) Doença Neurológica Crônica Incapacitante"
    if re.search(r"\b(i\s*69|g\s*81|g\s*82)\b", t) or "sequela de avc" in t or "sequelas de avc" in t:
        return [22], "OK", ""

    if "z74" in t:
        return [54], "PENDENCIA", "[Indicação] CID Z74 (dependência de cuidador) associado provisoriamente a (54) >=60 anos hospitalizado/ILPI — confirmar ILPI/internação"
    if "j18" in t or "j.18" in t:
        if "internac" in t:
            return [54], "PENDENCIA", "[Indicação] CID J18.9 com internação recente — confirmar se segue hospitalizado/ILPI (54) ou possui pneumopatia crônica"
        return None, "PENDENCIA", "[Indicação] CID J18.9 (pneumonia aguda não especificada) não consta como critério CRIE isolado"

    return None, "PENDENCIA", f"[Indicação] '{texto_indicacao}' sem mapeamento automático seguro no Go.Data"


# Vacinas que NÃO devem ser listadas na coluna 'Imunobiológicos solicitados' na codificação
VACINAS_NAO_CODIFICAR_NORM = {
    normalizar_texto("Vacina hepatite B recombinante (HB)"),
    normalizar_texto("Vacina sarampo, caxumba e rubéola (tríplice viral)"),
}


def mapear_imunobiologicos(
    imuno_orig: str, ind_nums: list[int], imunos_by_num: dict[int, list[str]]
) -> tuple[str, list[str], list[str]]:
    """
    Retorna (texto_vacinas_codificado, pendencias_vacinas, atencoes_vacinas).
    Trava rígida: somente vacinas existentes na lista suspensa da indicação permanecem,
    excluindo sempre as vacinas listadas em VACINAS_NAO_CODIFICAR_NORM.
    """
    pendencias: list[str] = []
    atencoes: list[str] = []
    opcoes_validas: list[str] = []
    for n in ind_nums:
        for opt in imunos_by_num.get(n, []):
            if normalizar_texto(opt) in VACINAS_NAO_CODIFICAR_NORM:
                continue
            if opt not in opcoes_validas:
                opcoes_validas.append(opt)

    def achar_opcao(padroes: list[str]) -> str | None:
        for opt in opcoes_validas:
            on = normalizar_texto(opt)
            if any(p in on for p in padroes):
                return opt
        return None

    txt = str(imuno_orig or "").strip()
    txt_limpo = re.sub(r"\([^)]*obrigat[oó]rio[^)]*\)", "", txt, flags=re.I)
    partes = [p.strip() for p in re.split(r"[,;\n]+", txt_limpo) if p.strip()]
    itens: list[str] = []
    for p in partes:
        if "/" in p and "dtpa" in normalizar_texto(p):
            itens.extend([x.strip() for x in p.split("/") if x.strip()])
        elif normalizar_texto(p) == "vsr - zoster":
            itens.extend(["VSR", "Zoster"])
        else:
            itens.append(p)

    escolhidos: list[str] = []
    nao_listados: list[str] = []

    def add_unico(val: str | None):
        if val and val not in escolhidos:
            escolhidos.append(val)

    for item in itens:
        itn = normalizar_texto(item)
        if not itn:
            continue
        # Pneumo 13, Pneumo 15, Pneumo 23 (VPC13/VPP23/PCV13/PPV23/Prevenar/Pneumovax) -> sempre Pneumo 20 (VPC20)
        if _eh_item_pneumo(itn):
            opt = achar_opcao(["vpc20", "pneumococica 20"])
            if opt:
                add_unico(opt)
            else:
                nao_listados.append(item)
        elif "hepatite a" in itn or itn == "ha":
            opt = achar_opcao(["hepatite a"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif "hepatite b" in itn or itn == "hb":
            nao_listados.append(f"{item} (não listar na codificação)")
        elif "hemophilus" in itn or "haemophilus" in itn or "hib" in itn:
            opt = achar_opcao(["haemophilus", "(hib)"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif "meningo acwy" in itn or "menacwy" in itn or "acwy" in itn:
            opt = achar_opcao(["acwy"])
            if opt:
                add_unico(opt)
            elif achar_opcao(["meningococica c"]):
                nao_listados.append(f"{item} (categoria só possui MenC)")
            else:
                nao_listados.append(item)
        elif any(k in itn for k in ("meningo c", "meningococica c", "menc")):
            opt = achar_opcao(["meningococica c"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif "hpv" in itn:
            opt = achar_opcao(["hpv"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif "varicela" in itn:
            opt = achar_opcao(["vacina varicela (vz)"])
            if "zoster" in itn:
                atencoes.append("[Vacinas] Original escreveu 'VARICELA ZOSTER' — confirmar se é Varicela (VZ) ou Herpes-Zoster")
            add_unico(opt) if opt else nao_listados.append(item)
        elif "zoster" in itn:
            nao_listados.append(f"{item} (não existe no Go.Data)")
        elif "vsr" in itn or "sincicial" in itn:
            nao_listados.append(f"{item} (VSR adulto não existe no Go.Data)")
        elif any(k in itn for k in ("mpox", "m pox", "key pox", "monkey")):
            opt = achar_opcao(["mpox"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif "hexa" in itn:
            opt = achar_opcao(["hexa acelular"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif itn == "dtpa":
            opt = achar_opcao(["tipo adulto (dtpa)"]) if item == "dTpa" else achar_opcao(["pertussis acelular (dtpa)", "tipo adulto (dtpa)"])
            add_unico(opt) if opt else nao_listados.append(f"{item} (não existe nesta indicação)")
        elif "covid" in itn:
            opt = achar_opcao(["covid"])
            add_unico(opt) if opt else nao_listados.append(item)
        elif itn == "vtv" or "triplice viral" in itn or "sarampo" in itn:
            nao_listados.append(f"{item} (não listar na codificação)")
        else:
            nao_listados.append(item)

    # Trava rígida: garante apenas vacinas presentes exatamente na(s) lista(s) suspensa(s)
    # e nunca lista as vacinas bloqueadas na codificação (HB e Tríplice Viral)
    permitidas_set = set(opcoes_validas)
    escolhidos = [
        v for v in escolhidos
        if v in permitidas_set and normalizar_texto(v) not in VACINAS_NAO_CODIFICAR_NORM
    ]

    if nao_listados and not escolhidos:
        pendencias.append("[Vacinas] Nenhuma vacina solicitada existe na lista suspensa desta indicação: " + ", ".join(nao_listados))

    if not escolhidos:
        return "[REVISAR - NENHUMA VACINA NA LISTA SUSPENSA]", pendencias, atencoes
    return "; ".join(escolhidos), pendencias, atencoes


# === 3. CRUZAMENTO DA ABA ORIGINAL COM A CONFERÊNCIA DOS ANEXOS ===
def carregar_auditoria_anexos() -> dict[int, dict]:
    if not os.path.exists(ARQUIVO_AUDITORIA_ANEXOS):
        return {}
    with open(ARQUIVO_AUDITORIA_ANEXOS, "r", encoding="utf-8") as f:
        dados = json.load(f)
    por_linha = dados.get("por_linha", dados)
    return {int(k): v for k, v in por_linha.items()}


def salvar_auditoria_anexos(auditoria_por_linha: dict[int, dict]):
    ordenado = {str(k): auditoria_por_linha[k] for k in sorted(auditoria_por_linha)}
    with open(ARQUIVO_AUDITORIA_ANEXOS, "w", encoding="utf-8") as f:
        json.dump({"por_linha": ordenado}, f, ensure_ascii=False, indent=2)


def _baixar_anexo_triagem(servico_drive, link: str, prefixo: str, num_linha: int) -> tuple[bool, str, str]:
    """Baixa anexo do Drive e valida integridade básica. Retorna (ok, caminho_ou_vazio, mensagem)."""
    fid = extrair_id_drive(link)
    if not fid:
        return False, "", "Link sem ID válido do Google Drive"
    os.makedirs(PASTA_ANEXOS_TRIAGEM, exist_ok=True)
    destino = os.path.join(PASTA_ANEXOS_TRIAGEM, f"L{num_linha:03d}_{prefixo}_{fid[:8]}.pdf")
    try:
        if not (os.path.exists(destino) and os.path.getsize(destino) > 0):
            req = servico_drive.files().get_media(fileId=fid, supportsAllDrives=True)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, req)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            with open(destino, "wb") as out:
                out.write(buf.getvalue())
    except Exception as exc:
        return False, "", f"Erro ao baixar do Drive: {exc}"

    tamanho = os.path.getsize(destino)
    if tamanho == 0:
        return False, destino, "Arquivo vazio (0 bytes)"
    with open(destino, "rb") as fp:
        cab = fp.read(16)
    eh_img = cab.startswith(b"\xff\xd8\xff") or cab.startswith(b"\x89PNG")
    if not cab.startswith(b"%PDF") and not eh_img:
        return False, destino, f"Arquivo não é PDF/imagem válido ({tamanho} bytes)"
    if cab.startswith(b"%PDF") and tamanho < 1200:
        return False, destino, f"PDF suspeito/em branco ({tamanho} bytes)"
    return True, destino, "OK"


_PS_WIN_OCR_SCRIPT = r"""
param([string]$ImgPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime] | Out-Null

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) {
    $lang = New-Object Windows.Globalization.Language("pt-BR")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
if ($engine) {
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $result.Text
}
"""
_CAMINHO_PS_OCR: str | None = None


def _rodar_win_ocr_em_imagem(caminho_img: str) -> str:
    global _CAMINHO_PS_OCR
    if os.name != "nt" or not os.path.exists(caminho_img):
        return ""
    try:
        if not _CAMINHO_PS_OCR or not os.path.exists(_CAMINHO_PS_OCR):
            _CAMINHO_PS_OCR = os.path.join(tempfile.gettempdir(), "crie_win_ocr.ps1")
            with open(_CAMINHO_PS_OCR, "w", encoding="utf-8") as fp:
                fp.write(_PS_WIN_OCR_SCRIPT)
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", _CAMINHO_PS_OCR, os.path.abspath(caminho_img)],
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            creationflags=flags,
        )
        return out.strip()
    except Exception:
        return ""


def _texto_pdf_insuficiente(texto: str) -> bool:
    """Retorna True se o texto via pypdf for vazio/curto ou apenas cabeçalho/rodapé de impressão (Gmail/Drive/WhatsApp)."""
    t = str(texto or "").strip()
    if len(t) < 40:
        return True
    limpo = re.sub(r"https?://\S+|file:///\S+|about:blank", " ", t, flags=re.I)
    limpo = re.sub(r"\b[\w\-.]+\.(?:jpe?g|png|webp|heic|bmp|tiff?|pdf)\b", " ", limpo, flags=re.I)
    limpo = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", " ", limpo)
    limpo = re.sub(r"\b\d{1,2}:\d{2}(?:\s*[AP]M)?\b", " ", limpo, flags=re.I)
    limpo = re.sub(r"\b\d+\s*/\s*\d+\b", " ", limpo)
    letras = re.findall(r"[A-Za-zÀ-ÿ]{2,}", limpo)
    return len(" ".join(letras)) < 30


_PALAVRAS_MEDICAS_OCR = (
    "saude", "sus", "prefeitura", "florianopolis", "vacina", "vacinacao", "paciente",
    "solicito", "cid", "crm", "coren", "receituario", "medico", "clinica", "unidade",
    "endereco", "nome", "pneumo", "hpv", "hepatite", "meningo", "varicela", "data",
    "cpf", "cns", "secretaria", "municipal", "hospital", "formulario", "prescricao",
)


def _pontuar_texto_ocr(texto: str, nome_alvo: str = "") -> int:
    """Pontua a legibilidade em português do OCR e dá bônus alto quando reconhece o nome do paciente."""
    if not texto or not texto.strip():
        return 0
    tn = normalizar_texto(texto)
    palavras = set(re.findall(r"[a-z0-9]+", tn))
    pontos = sum(2 for kw in _PALAVRAS_MEDICAS_OCR if kw in palavras)
    if nome_alvo and _nome_bate_com_texto(nome_alvo, texto, extrair_campo_nome=False, tolerancia_ocr=True)[0]:
        pontos += 60
    return pontos


def _ocr_pdf_ou_imagem_windows(caminho: str, nome_alvo: str = "") -> str:
    """Executa OCR nativo offline do Windows em fotos/PDFs escaneados, testando rotações com pontuação em PT-BR."""
    if os.name != "nt" or not caminho or not os.path.exists(caminho):
        return ""
    try:
        with open(caminho, "rb") as fp:
            cab = fp.read(8)
        if not cab.startswith(b"%PDF"):
            if Image is None:
                return _rodar_win_ocr_em_imagem(caminho)
            pil_img = Image.open(caminho)
            if ImageOps is not None:
                pil_img = ImageOps.exif_transpose(pil_img)
            pil_img = pil_img.convert("RGB")
            return _ocr_pil_com_rotacao(pil_img, nome_alvo=nome_alvo)
        if PdfReader is None:
            return ""
        reader = PdfReader(caminho)
        textos: list[str] = []
        for idx_pg, pg in enumerate(reader.pages[:2]):
            try:
                imgs = list(pg.images)
            except Exception:
                continue
            for idx_im, im in enumerate(imgs[:2]):
                if Image is not None:
                    pil_img = Image.open(io.BytesIO(im.data))
                    if ImageOps is not None:
                        pil_img = ImageOps.exif_transpose(pil_img)
                    pil_img = pil_img.convert("RGB")
                    t = _ocr_pil_com_rotacao(pil_img, nome_alvo=nome_alvo, sufixo=f"{idx_pg}_{idx_im}")
                else:
                    tmp_png = os.path.join(tempfile.gettempdir(), f"crie_ocr_{os.getpid()}_{idx_pg}_{idx_im}.png")
                    try:
                        with open(tmp_png, "wb") as out:
                            out.write(im.data)
                        t = _rodar_win_ocr_em_imagem(tmp_png)
                    finally:
                        if os.path.exists(tmp_png):
                            try:
                                os.remove(tmp_png)
                            except Exception:
                                pass
                if t:
                    textos.append(t)
        return "\n".join(textos).strip()
    except Exception:
        return ""


def _ocr_pil_com_rotacao(pil_img, nome_alvo: str = "", sufixo: str = "0") -> str:
    """Roda OCR na imagem PIL testando 0° e, se necessário, 270°/90°/180° pelo melhor score em português/nome."""
    w, h = pil_img.size
    if max(w, h) < 1200:
        escala = 1600 / max(1, max(w, h))
        pil_img = pil_img.resize((int(w * escala), int(h * escala)))

    tmp_png = os.path.join(tempfile.gettempdir(), f"crie_ocr_{os.getpid()}_{sufixo}.png")
    melhor_txt = ""
    melhor_score = -1
    try:
        for ang in (0, 270, 90, 180):
            img_atual = pil_img if ang == 0 else pil_img.rotate(ang, expand=True)
            img_atual.save(tmp_png, format="PNG")
            t = _rodar_win_ocr_em_imagem(tmp_png)
            sc = _pontuar_texto_ocr(t, nome_alvo=nome_alvo)
            if (sc > melhor_score) or (sc == melhor_score and len(t) > len(melhor_txt)):
                melhor_score = sc
                melhor_txt = t
            # Para imediatamente se reconheceu o nome do paciente (score >= 60)
            # ou se em 0° já leu texto médico limpo e não há nome alvo
            if melhor_score >= 60:
                break
            if ang == 0 and not nome_alvo and melhor_score >= 6:
                break
        return melhor_txt
    finally:
        if os.path.exists(tmp_png):
            try:
                os.remove(tmp_png)
            except Exception:
                pass


def _extrair_texto_pdf_local(caminho: str) -> str:
    if not caminho or not os.path.exists(caminho) or PdfReader is None:
        return ""
    try:
        with open(caminho, "rb") as fp:
            if not fp.read(5).startswith(b"%PDF"):
                return ""
        reader = PdfReader(caminho)
        return "\n".join((pg.extract_text() or "") for pg in reader.pages)
    except Exception:
        return ""


def _parece_caderneta_texto(texto: str) -> bool:
    tn = normalizar_texto(texto)
    return any(k in tn for k in ("caderneta de vacinacao", "espelho de vacin", "celk saude", "vacina rev du", "data de aprazamento"))


def _extrair_pneumo23_celk(texto_pdf: str) -> list[str]:
    """Extrai datas exatas de doses APLICADAS de Pneumo 23 em cadernetas CELK (ignora aprazamentos e validades)."""
    linhas = [l.strip() for l in texto_pdf.splitlines() if l.strip()]
    datas: list[str] = []
    i = 0
    pat_cab_vacina = re.compile(
        r"^(covid|influenza|hepatite|dupla|dtpa|dt\b|febre|hpv|varicela|mening|triplice|tetra|hexa|penta|"
        r"vip|vop|bcg|rotavirus|pneumo\s*(10|13|15|20)|pneumococica\s*(10|13|15|20)|pneumococo\b|vacina\b|"
        r"rua\b|avenida\b|servidao\b|rodovia\b|estrada\b|florianopolis|cs\s|sus\s|caderneta|secretaria|emitido|nome:)",
        re.I,
    )
    pat_p23 = re.compile(r"pneumo\w*\s*23|vpp\s*23|ppv\s*23|pneumovax", re.I)

    while i < len(linhas):
        bloco_nome = normalizar_texto(linhas[i])
        prox = normalizar_texto(linhas[i + 1]) if i + 1 < len(linhas) else ""
        eh_p23 = bool(pat_p23.search(bloco_nome)) or (
            bloco_nome in ("pneumococica", "pneumo", "vacina pneumococica") and prox.startswith("23")
        )
        if eh_p23:
            i += 1
            while i < len(linhas) and not re.match(r"^\d{2}/\d{2}/\d{4}$", linhas[i]):
                if re.match(r"^(vacina|covid|influenza|hepatite|dupla|rua|avenida|florianopolis|emitido)", normalizar_texto(linhas[i])):
                    break
                i += 1
            dose_datas_temp: list[str] = []
            pular_proxima_data = False
            while i < len(linhas):
                ln = linhas[i]
                ln_n = normalizar_texto(ln)
                if "aprazamento" in ln_n:
                    dose_datas_temp = []
                    pular_proxima_data = True
                    i += 1
                elif re.match(r"^\d{2}/\d{2}/\d{4}$", ln):
                    if pular_proxima_data:
                        pular_proxima_data = False
                    elif not dose_datas_temp:
                        dose_datas_temp.append(ln)
                    i += 1
                elif re.match(r"^\d{7}$", ln):
                    if dose_datas_temp:
                        datas.append(dose_datas_temp[0])
                        dose_datas_temp = []
                    pular_proxima_data = False
                    i += 1
                elif pat_cab_vacina.match(ln_n) or (
                    ln_n in ("pneumococica", "pneumo") and i + 1 < len(linhas) and normalizar_texto(linhas[i + 1]).startswith("23")
                ):
                    break
                else:
                    i += 1
            continue
        i += 1
    return list(dict.fromkeys(datas))


def _token_presente_fuzzy(token: str, palavras_txt: set[str], tolerancia_ocr: bool = False) -> bool:
    if token in palavras_txt:
        return True
    limiar = 0.72 if tolerancia_ocr else 0.85
    max_diff = 2 if tolerancia_ocr else 1
    for p in palavras_txt:
        if abs(len(p) - len(token)) <= max_diff and difflib.SequenceMatcher(None, token, p).ratio() >= limiar:
            return True
    return False


def _nome_bate_com_texto(
    nome_planilha: str,
    texto: str,
    extrair_campo_nome: bool = False,
    tolerancia_ocr: bool = False,
) -> tuple[bool, str]:
    nome_lido = ""
    if extrair_campo_nome:
        m = re.search(r"Nome:\s*(.+)", texto)
        if m:
            nome_lido = re.split(r"\bSexo:", m.group(1).strip(), flags=re.I)[0].strip()
    alvo_txt = normalizar_texto(nome_lido or texto)
    tokens = [t for t in re.split(r"\s+", normalizar_texto(nome_planilha)) if len(t) >= 3 and t not in ("dos", "das", "del")]
    if not tokens or not alvo_txt:
        return True, nome_lido
    palavras_txt = set(re.findall(r"[a-z0-9]+", alvo_txt))
    primeiro_ok = _token_presente_fuzzy(tokens[0], palavras_txt, tolerancia_ocr=tolerancia_ocr)
    ratio = sum(1 for t in tokens if _token_presente_fuzzy(t, palavras_txt, tolerancia_ocr=tolerancia_ocr)) / len(tokens)
    return (primeiro_ok and ratio >= 0.5), nome_lido


def _auditar_via_gemini_api(
    api_key: str,
    nome_pac: str,
    ind_orig: str,
    vac_orig: str,
    path_presc: str,
    path_cad: str,
) -> dict | None:
    """Usa Gemini 2.5 Flash via API REST (se GEMINI_API_KEY estiver configurada) para ler PDFs escaneados."""
    if not api_key:
        return None
    parts = []
    for rotulo, path in [("PRESCRICAO", path_presc), ("CADERNETA", path_cad)]:
        if path and os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, "rb") as fp:
                raw = fp.read()
            mime = "application/pdf" if raw.startswith(b"%PDF") else (
                "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg"
            )
            parts.append({"text": f"Anexo {rotulo}:"})
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode("ascii")}})
    if not parts:
        return None

    prompt = (
        f"Audite os anexos CRIE do paciente '{nome_pac}' (Indicação planilha: '{ind_orig}' | Vacinas: '{vac_orig}'). "
        "Retorne APENAS JSON válido com os campos exatos: "
        '{"anexos_invertidos": bool, "presc_nome_status": "OK"|"NOME_DIVERGENTE"|"DOC_ERRADO", '
        '"presc_indicacao_status": "OK"|"DIVERGENTE_PLANILHA"|"AUSENTE", "presc_indicacao_lida": str, '
        '"presc_medico_crm_status": "OK"|"AUSENTE", "presc_medico_crm_lido": str, '
        '"profissional_enfermeiro": bool, "vacinas_descritas_prescricao": [str], '
        '"prematuro_ig_texto": str, "prematuro_peso_texto": str, '
        '"cad_status": "OK"|"NOME_DIVERGENTE"|"DOC_ERRADO"|"VAZIA_OU_INVALIDA", '
        '"pneumo23_doses": int, "pneumo23_datas": [str], "parecer_geral": "OK"|"ATENCAO"|"PENDENCIA", "resumo_planilha": str}. '
        "Regras: conte SOMENTE doses APLICADAS de Pneumo 23 (VPP23, ignore aprazamentos e Pneumo 10/13/20); "
        "pedidos de Pneumo 13 ou Pneumo 23 na prescrição valem como solicitação válida de Pneumo 20 (VPC20); "
        "médico/CRM parcialmente ilegível é OK (só AUSENTE se não houver nada); "
        "liste em vacinas_descritas_prescricao todas as vacinas explicitamente solicitadas na prescrição médica; "
        "em RN prematuro solicitando Hexa, extraia literalmente a idade gestacional (prematuro_ig_texto) e o peso ao nascer (prematuro_peso_texto) descritos na prescrição (obrigatório constar ambos e ser < 33 sem [até 32s6d] ou < 1500g); "
        "PrEP pode enfermeiro (COREN) ou só receita do medicamento; TARV e demais exigem médico (CRM); "
        "Hep A não exige exame anti-HAV; "
        "para asma/CID J45, transcreva integralmente em presc_indicacao_lida se consta 'moderada', 'moderado' ou 'grave' "
        "(aceitar moderada/moderado/grave como OK; marcar parecer_geral como PENDENCIA SOMENTE se na prescrição constar 'asma leve' ou apenas 'asma'/CID J45 sem especificar moderada/moderado/grave); "
        "exceção EXCLUSIVA para categoria (59) crianças de 5 a 11 anos solicitando vacina COVID-19: "
        "aceita tanto (caderneta + prescrição) quanto (duas cadernetas de vacina, sem pedido médico/CRM/CID) — "
        "se ambos os anexos forem cadernetas válidas do paciente neste caso (59), marcar presc_nome_status='OK', "
        "presc_indicacao_status='OK', presc_medico_crm_status='OK' e parecer_geral='OK'."
    )
    parts.append({"text": prompt})
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        txt = body["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(txt)
    except Exception as exc:
        print(f"  [AVISO] Leitura visual Gemini falhou ({exc}); usando auditoria local.")
        return None


def auditar_anexos_linha_automatico(
    servico_drive,
    num_linha: int,
    nome_pac: str,
    ind_orig: str,
    vac_orig: str,
    link_presc: str,
    link_cad: str,
) -> dict:
    """Baixa e audita automaticamente prescrição e caderneta (local via pypdf + Gemini opcional p/ fotos)."""
    ok_p, path_p, msg_p = _baixar_anexo_triagem(servico_drive, link_presc, "presc", num_linha)
    ok_c, path_c, msg_c = _baixar_anexo_triagem(servico_drive, link_cad, "cad", num_linha)

    txt_p = _extrair_texto_pdf_local(path_p) if ok_p else ""
    txt_c = _extrair_texto_pdf_local(path_c) if ok_c else ""
    presc_usou_ocr = False
    cad_usou_ocr = False

    # Se algum anexo válido for imagem/escaneado (ou só cabeçalho de navegador) e houver GEMINI_API_KEY, usar visão completa
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key and ((ok_p and _texto_pdf_insuficiente(txt_p)) or (ok_c and _texto_pdf_insuficiente(txt_c))):
        via_ia = _auditar_via_gemini_api(api_key, nome_pac, ind_orig, vac_orig, path_p if ok_p else "", path_c if ok_c else "")
        if isinstance(via_ia, dict) and "parecer_geral" in via_ia:
            # Se a caderneta tiver texto digital CELK, garantir contagem 100% exata local
            if ok_c and not _texto_pdf_insuficiente(txt_c) and _parece_caderneta_texto(txt_c):
                dts_loc = _extrair_pneumo23_celk(txt_c)
                via_ia["pneumo23_doses"] = len(dts_loc)
                via_ia["pneumo23_datas"] = dts_loc
            return via_ia

    # Fallback automático: OCR nativo offline do Windows (sem API key!) para fotos, PDFs escaneados
    # ou PDFs impressos do Gmail/navegador (onde o pypdf só extrai a URL/nome do .jpg!)
    if ok_p and _texto_pdf_insuficiente(txt_p):
        ocr_p = _ocr_pdf_ou_imagem_windows(path_p, nome_alvo=nome_pac)
        if ocr_p:
            txt_p = ocr_p
            presc_usou_ocr = True
    if ok_c and _texto_pdf_insuficiente(txt_c):
        ocr_c = _ocr_pdf_ou_imagem_windows(path_c, nome_alvo=nome_pac)
        if ocr_c:
            txt_c = ocr_c
            cad_usou_ocr = True

    # Detecção automática de anexos invertidos
    anexos_invertidos = False
    if ok_p and ok_c and _parece_caderneta_texto(txt_p) and not _parece_caderneta_texto(txt_c):
        anexos_invertidos = True
        ok_p, ok_c = ok_c, ok_p
        path_p, path_c = path_c, path_p
        msg_p, msg_c = msg_c, msg_p
        txt_p, txt_c = txt_c, txt_p
        presc_usou_ocr, cad_usou_ocr = cad_usou_ocr, presc_usou_ocr

    notas_pend: list[str] = []
    notas_aten: list[str] = []

    # 1. Caderneta
    cad_status = "OK"
    p23_datas: list[str] = []
    if not ok_c:
        cad_status = "VAZIA_OU_INVALIDA"
        notas_pend.append(f"Caderneta inválida: {msg_c}")
    elif len(txt_c.strip()) >= 25:
        bate_nm, nm_cad = _nome_bate_com_texto(nome_pac, txt_c, extrair_campo_nome=True, tolerancia_ocr=cad_usou_ocr)
        if not bate_nm:
            cad_status = "NOME_DIVERGENTE"
            notas_pend.append(f"Caderneta pertence a outro paciente ('{nm_cad}')")
        p23_datas = _extrair_pneumo23_celk(txt_c)
    else:
        notas_aten.append("Caderneta em imagem ilegível — conferir visualmente nome e doses Pneumo 23")

    # 2. Prescrição
    presc_nome_st = "OK"
    presc_ind_st = "OK"
    presc_ind_lida = ""
    presc_med_st = "OK"
    presc_med_lido = ""
    prof_enf = False
    vacinas_extras_presc: list[str] = []
    presc_asma_moderada_grave: bool | None = None
    presc_texto_para_conferencia = ""
    presc_ilegivel_ocr = False
    presc_prematuro_info = {"ig_sem": None, "ig_dias": 0, "ig_txt": "", "peso_g": None, "peso_txt": ""}
    presc_parece_caderneta = bool(ok_p and len(txt_p.strip()) >= 25 and _parece_caderneta_texto(txt_p))
    ambos_anexos_caderneta = bool(presc_parece_caderneta and ok_c and len(txt_c.strip()) >= 25 and _parece_caderneta_texto(txt_c))

    if not ok_p:
        presc_nome_st = "DOC_ERRADO"
        notas_pend.append(f"Prescrição inválida: {msg_p}")
    elif len(txt_p.strip()) >= 25:
        bate_p, _ = _nome_bate_com_texto(
            nome_pac,
            txt_p,
            extrair_campo_nome=presc_parece_caderneta,
            tolerancia_ocr=presc_usou_ocr,
        )
        # Se era PDF com texto parcial mas não achou o nome, tenta OCR em imagens embutidas antes de condenar
        if not bate_p and not presc_usou_ocr and ok_p:
            ocr_extra = _ocr_pdf_ou_imagem_windows(path_p, nome_alvo=nome_pac)
            if ocr_extra:
                presc_usou_ocr = True
                txt_p = f"{txt_p}\n{ocr_extra}".strip()
                bate_p, _ = _nome_bate_com_texto(
                    nome_pac,
                    txt_p,
                    extrair_campo_nome=presc_parece_caderneta,
                    tolerancia_ocr=True,
                )
        if not bate_p:
            if presc_usou_ocr:
                notas_aten.append("Prescrição com nome manuscrito/pouco legível ao OCR — confirmar visualmente")
                if _parece_cabecalho_apenas_ocr(txt_p):
                    presc_ilegivel_ocr = True
            else:
                presc_nome_st = "NOME_DIVERGENTE"
                notas_pend.append("Prescrição não contém o nome do paciente da planilha")
        presc_texto_para_conferencia = txt_p if not presc_parece_caderneta else ""
        if not presc_parece_caderneta:
            presc_prematuro_info = _extrair_ig_e_peso_prescricao(txt_p)
        tn_p = normalizar_texto(txt_p)
        for padrao_ex, nome_ex in (
            (r"\b(vsr|sincicial|sincial|abrysvo|arexvy)\b", "VSR"),
            (r"\b(herpes\s*[-]?\s*zoster|shingrix)\b", "Herpes Zoster"),
            (r"\b(meningo\s*b|meningococica\s*b|menb|bexsero)\b", "Meningo B"),
            (r"\b(mpox|monkey\s*pox|m\s*pox)\b", "MPOX"),
            (r"\b(dengue|qdenga)\b", "Dengue"),
        ):
            if re.search(padrao_ex, tn_p) and nome_ex not in vacinas_extras_presc:
                vacinas_extras_presc.append(nome_ex)
        if any(k in tn_p for k in ("coren", "enfermeir")):
            prof_enf = True
            m_cor = re.search(r"coren[^\n]{0,30}", txt_p, re.I)
            presc_med_lido = m_cor.group(0).strip() if m_cor else "COREN"
        else:
            m_crm = re.search(r"crm[^\n]{0,30}", txt_p, re.I)
            if m_crm:
                presc_med_lido = m_crm.group(0).strip()
        m_cid = re.search(r"(?:cid(?:-?10)?[\s:;]*[a-z0-9]\d{2}(?:\.\d)?|\b[a-z]\d{2}\.\d\b)", txt_p, re.I)
        if m_cid:
            presc_ind_lida = m_cid.group(0).strip()
        if _cita_asma_ou_j45(tn_p) or _cita_asma_ou_j45(ind_orig):
            if _asma_moderada_ou_grave(tn_p):
                presc_asma_moderada_grave = True
                m_asma_ctx = re.search(
                    r"(?:asma|j\s*[\.\-]?\s*45)[^\n;]{0,60}(?:moderad[ao]s?|graves?|\bmod\.?\b)"
                    r"|(?:moderad[ao]s?|graves?)[^\n;]{0,40}(?:asma|j\s*[\.\-]?\s*45)",
                    txt_p,
                    re.I,
                )
                txt_asma = m_asma_ctx.group(0).strip() if m_asma_ctx else "Asma moderada/grave"
                presc_ind_lida = f"{presc_ind_lida} - {txt_asma}".strip(" -") if presc_ind_lida else txt_asma
            elif _cita_asma_ou_j45(tn_p):
                presc_asma_moderada_grave = False
                if _asma_apenas_leve(tn_p):
                    presc_ind_lida = f"{presc_ind_lida} - Asma leve".strip(" -") if presc_ind_lida else "Asma leve"
                elif not presc_ind_lida:
                    presc_ind_lida = "Asma"
    else:
        presc_ilegivel_ocr = True
        notas_aten.append("Prescrição manuscrita/ilegível ao OCR — conferir visualmente nome, vacina(s), CID e assinatura")

    if notas_pend:
        parecer = "PENDENCIA"
        resumo = " | ".join(notas_pend + notas_aten)
    elif notas_aten:
        parecer = "ATENCAO"
        resumo = " | ".join(notas_aten)
    else:
        parecer = "OK"
        resumo = "OK"

    return {
        "linha": num_linha,
        "anexos_invertidos": anexos_invertidos,
        "presc_parece_caderneta": presc_parece_caderneta,
        "ambos_anexos_caderneta": ambos_anexos_caderneta,
        "presc_nome_status": presc_nome_st,
        "presc_indicacao_status": presc_ind_st,
        "presc_indicacao_lida": presc_ind_lida,
        "presc_asma_moderada_grave": presc_asma_moderada_grave,
        "presc_medico_crm_status": presc_med_st,
        "presc_medico_crm_lido": presc_med_lido,
        "profissional_enfermeiro": prof_enf,
        "presc_ilegivel_ocr": presc_ilegivel_ocr,
        "presc_texto_ocr": presc_texto_para_conferencia[:3500],
        "presc_ig_sem": presc_prematuro_info["ig_sem"],
        "presc_ig_dias": presc_prematuro_info["ig_dias"],
        "presc_ig_texto": presc_prematuro_info["ig_txt"],
        "presc_peso_gramas": presc_prematuro_info["peso_g"],
        "presc_peso_texto": presc_prematuro_info["peso_txt"],
        "cad_status": cad_status,
        "pneumo23_doses": len(p23_datas),
        "pneumo23_datas": p23_datas,
        "vacinas_extras_prescricao": vacinas_extras_presc,
        "parecer_geral": parecer,
        "resumo_planilha": resumo,
    }


def verificar_integridade_pdf_drive(servico_drive, link: str, prefixo: str, num_linha: int) -> tuple[bool, str]:
    ok, _dest, msg = _baixar_anexo_triagem(servico_drive, link, prefixo, num_linha)
    return ok, msg


def limpar_prefixo_relatorio(texto: str) -> str:
    return re.sub(r"^(PEND[ÊE]NCIA|ATEN[ÇC][ÃA]O|REVISAR)\s*:\s*", "", str(texto or "").strip(), flags=re.I).strip()


def calcular_idade_anos(dn_str: str = "", idade_str: str = "") -> int | None:
    """Calcula a idade em anos completos pela Data de nascimento (preferencial) ou coluna Idade."""
    dn_limpa = str(dn_str or "").strip()
    if dn_limpa:
        hoje = datetime.now().date()
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
            try:
                dt = datetime.strptime(dn_limpa[:10], fmt).date()
                if dt.year > hoje.year:
                    dt = dt.replace(year=dt.year - 100)
                idade = hoje.year - dt.year - ((hoje.month, hoje.day) < (dt.month, dt.day))
                if 0 <= idade <= 130:
                    return idade
            except ValueError:
                continue

    id_norm = normalizar_texto(idade_str)
    if id_norm and not any(k in id_norm for k in ("mes", "dia", "sem")):
        m = re.search(r"\b(\d{1,3})\b", id_norm)
        if m:
            val = int(m.group(1))
            if 0 <= val <= 130:
                return val
    return None


def _eh_item_pneumo(texto: str) -> bool:
    t = normalizar_texto(texto)
    return (
        any(k in t for k in (
            "pneumo", "pnemo", "vpc20", "vpc15", "vpc13", "vpc 20", "vpc 15", "vpc 13",
            "vpp23", "vpp 23", "ppv23", "ppv 23", "pcv13", "pcv 13", "pcv15", "pcv20",
            "prevenar", "pneumovax",
        ))
        or bool(re.search(r"\b(?:pn|p)\s*(13|15|20|23)\b", t))
    )


def solicita_apenas_pneumo20(imuno_orig: str, imuno_cod: str) -> bool:
    """Retorna True se o pedido solicita exclusivamente Pneumocócica 20 (VPC20)."""
    cod_limpo = re.sub(r"^(\[REVISAR[^\]]*\]\s*)+", "", str(imuno_cod or "").strip(), flags=re.I).strip()
    if cod_limpo and not cod_limpo.startswith("["):
        itens_cod = [x.strip() for x in cod_limpo.split(";") if x.strip()]
        if itens_cod:
            return len(itens_cod) == 1 and _eh_item_pneumo(itens_cod[0])

    txt = re.sub(r"\([^)]*obrigat[oó]rio[^)]*\)", "", str(imuno_orig or ""), flags=re.I).strip()
    itens_orig = [p.strip() for p in re.split(r"[,;\n]+", txt) if p.strip()]
    if not itens_orig:
        return False
    return all(_eh_item_pneumo(it) for it in itens_orig)


def cruzar_todos_processos(
    cs_orig: str,
    ind_orig: str,
    imuno_orig: str,
    med_planilha: str,
    esp_planilha: str,
    aud_linha: dict | None,
    unidades_gd: list[str],
    ind_by_num: dict[int, str],
    imunos_by_num: dict[int, list[str]],
    dn_orig: str = "",
    idade_orig: str = "",
) -> tuple[str, str, str, bool, str, str]:
    """
    Executa todos os processos da triagem e consolida TODAS as pendências/atenções
    em um único relatório final por caso.
    Retorna: (cs_cod, imuno_cod, ind_cod, trocar_links, status_final, relatorio_unico)
    """
    pendencias: list[str] = []
    atencoes: list[str] = []
    trocar_links = False

    # Processo 1: Unidade de saúde
    cs_cod, pend_cs = resolver_unidade(cs_orig, unidades_gd)
    pendencias.extend(pend_cs)

    idade_anos = calcular_idade_anos(dn_orig, idade_orig)

    # Processo 2: Indicação clínica (cruzada com a prescrição médica em anexo)
    ind_nums, nivel_ind, det_ind = classificar_texto_indicacao(ind_orig, imuno_orig, idade_anos=idade_anos)

    if aud_linha is None:
        if det_ind:
            (pendencias if nivel_ind == "PENDENCIA" else atencoes).append(det_ind)
        eh_cat59_sem_aud = eh_covid_crianca_5_11_cat59(ind_nums, imuno_orig, "", idade_anos)
        if eh_solicitante_enfermeiro(med_planilha, esp_planilha, None) and not eh_indicacao_prep(ind_nums, ind_orig) and not eh_cat59_sem_aud:
            pendencias.append("[Prescrição] Assinatura de enfermeiro (COREN) em indicação fora de PrEP — exige prescrição médica (TARV e demais indicações exigem médico/CRM)")
            base = "; ".join(ind_by_num[n] for n in ind_nums) if ind_nums else ind_orig.strip()
            ind_cod = f"[REVISAR - PRESCRIÇÃO DE ENFERMEIRO FORA DE PrEP] {base}"
        elif ind_nums is None:
            ind_cod = f"[REVISAR] {ind_orig.strip()}"
        else:
            ind_cod = "[PENDENTE CONFERÊNCIA PRESCRIÇÃO] " + "; ".join(ind_by_num[n] for n in ind_nums)
        pendencias.append("[Anexos] Prescrição médica e caderneta ainda não conferidas visualmente")
        if ind_nums:
            imuno_cod, p_vac, a_vac = mapear_imunobiologicos(imuno_orig, ind_nums, imunos_by_num)
            pendencias.extend(p_vac)
            atencoes.extend(a_vac)
        else:
            imuno_cod = f"[REVISAR] {imuno_orig.strip()}"
    else:
        trocar_links = bool(aud_linha.get("anexos_invertidos", False))
        presc_nome_st = aud_linha.get("presc_nome_status", "OK")
        presc_ind_st = aud_linha.get("presc_indicacao_status", "OK")
        presc_ind_lida = aud_linha.get("presc_indicacao_lida", "")
        presc_med_st = aud_linha.get("presc_medico_crm_status", "OK")
        cad_st = aud_linha.get("cad_status", "OK")
        parecer_anexo = aud_linha.get("parecer_geral", "OK")
        resumo_anexo = limpar_prefixo_relatorio(aud_linha.get("resumo_planilha", ""))

        # Se a aba ORIGINAL citou apenas J45/Asma mas a prescrição confirma Asma moderada/moderado/grave -> libera OK em (3)
        if (
            ind_nums is None
            and _cita_asma_ou_j45(ind_orig)
            and (
                aud_linha.get("presc_asma_moderada_grave") is True
                or _asma_moderada_ou_grave(presc_ind_lida)
            )
        ):
            ind_nums = [3]
        # Se a aba ORIGINAL citou prematuridade sem números mas a prescrição traz IG (<33s) ou Peso (<1500g) válidos
        elif (
            ind_nums is None
            and "prematur" in normalizar_texto(f"{ind_orig} {presc_ind_lida}")
            and (
                (aud_linha.get("presc_ig_sem") is not None and int(aud_linha["presc_ig_sem"]) < 33)
                or (aud_linha.get("presc_peso_gramas") is not None and int(aud_linha["presc_peso_gramas"]) < 1500)
            )
        ):
            ind_nums = [40]
            det_ind = ""
        # Se a aba ORIGINAL falhou na indicação, tentar recodificar pela prescrição em anexo
        elif ind_nums is None and presc_ind_st in ("OK", "DIVERGENTE_PLANILHA") and presc_ind_lida:
            nums_p, niv_p, det_p = classificar_texto_indicacao(presc_ind_lida, imuno_orig, idade_anos=idade_anos)
            if nums_p is not None:
                ind_nums = nums_p
                atencoes.append(
                    f"[Indicação/Prescrição] Recodificada pela prescrição em anexo ('{presc_ind_lida}'; na ORIGINAL constava '{ind_orig.strip()}')"
                )
                if det_p:
                    (pendencias if niv_p == "PENDENCIA" else atencoes).append(det_p)
            elif det_ind:
                (pendencias if nivel_ind == "PENDENCIA" else atencoes).append(det_ind)
        elif det_ind:
            (pendencias if nivel_ind == "PENDENCIA" else atencoes).append(det_ind)

        # Processo 3: Imunobiológicos (com trava rígida contra a lista suspensa)
        if ind_nums is None:
            ind_cod = f"[REVISAR] {ind_orig.strip()}"
            # Mesmo quando a indicação precisa de revisão, preserva todas as vacinas pedidas
            # (convertendo Pneumo 13/23 -> VPC20 sem descartar as demais!)
            todas_opcoes_gd = [opt for opts in imunos_by_num.values() for opt in opts]
            imuno_cod, _, _ = mapear_imunobiologicos(imuno_orig, [0], {0: list(dict.fromkeys(todas_opcoes_gd))})
            if imuno_cod.startswith("[REVISAR"):
                imuno_cod = f"[REVISAR] {imuno_orig.strip()}"
        else:
            ind_cod = "; ".join(ind_by_num[n] for n in ind_nums)
            imuno_cod, p_vac, a_vac = mapear_imunobiologicos(imuno_orig, ind_nums, imunos_by_num)
            pendencias.extend(p_vac)
            atencoes.extend(a_vac)
            if imuno_cod.startswith("[REVISAR"):
                ind_cod = f"[REVISAR - VACINAS FORA DA LISTA SUSPENSA] {ind_cod}"

        if trocar_links:
            atencoes.append("[Anexos] Prescrição e caderneta estavam invertidos na ORIGINAL e foram organizados corretamente nas colunas de link")

        # Processo 4: Regras de bloqueio de prescrição, caderneta e critério vacinal
        # Exceção EXCLUSIVA da categoria (59) Crianças 5-11 anos (vacina COVID-19):
        # aceita tanto (caderneta + prescrição) quanto (duas cadernetas, sem pedido médico/CRM/CID).
        eh_cat59_covid = eh_covid_crianca_5_11_cat59(ind_nums, imuno_orig, imuno_cod, idade_anos)
        eh_duas_cadernetas = bool(aud_linha.get("ambos_anexos_caderneta") or aud_linha.get("presc_parece_caderneta"))

        # Critério Pneumo 20 x 2 doses aplicadas de Pneumo 23 na caderneta
        pneumo23_doses = int(aud_linha.get("pneumo23_doses") or 0)
        pneumo23_datas = aud_linha.get("pneumo23_datas") or []
        solicita_vpc20 = "vpc20" in normalizar_texto(imuno_cod) or _eh_item_pneumo(imuno_orig)
        if solicita_vpc20 and pneumo23_doses >= 2:
            datas_txt = f" ({', '.join(pneumo23_datas)})" if pneumo23_datas else ""
            imuno_cod = f"[REVISAR - JÁ POSSUI {pneumo23_doses} DOSES PNEUMO 23] {imuno_cod}"
            pendencias.append(
                f"[Caderneta/Critério] Paciente já possui {pneumo23_doses} doses aplicadas de Pneumocócica 23{datas_txt} — sem critério para Pneumocócica 20 (VPC20)"
            )

        eh_enf = eh_solicitante_enfermeiro(med_planilha, esp_planilha, aud_linha)
        eh_prep = eh_indicacao_prep(ind_nums, f"{ind_orig} {presc_ind_lida}")
        if eh_enf and not eh_prep and not eh_cat59_covid:
            ind_cod = f"[REVISAR - PRESCRIÇÃO DE ENFERMEIRO FORA DE PrEP] {ind_cod}"
            pendencias.append(
                f"[Prescrição] Assinada por enfermeiro ({aud_linha.get('presc_medico_crm_lido', '')}) em indicação fora de PrEP — exige prescrição médica (TARV e demais indicações exigem médico/CRM)"
            )

        # Critério Asma (3): prescrição médica precisa descrever explicitamente Asma moderada/moderado ou grave
        # (rejeita asma leve ou só asma; aceita moderada/moderado/grave)
        if ind_nums and 3 in ind_nums:
            flag_asma_presc = aud_linha.get("presc_asma_moderada_grave")
            presc_so_j45_sem_gravidade = (
                flag_asma_presc is False
                or _asma_apenas_leve(presc_ind_lida)
                or (
                    flag_asma_presc is None
                    and not _asma_moderada_ou_grave(ind_orig)
                    and _cita_asma_ou_j45(presc_ind_lida)
                    and not _asma_moderada_ou_grave(f"{presc_ind_lida} {resumo_anexo}")
                )
            )
            if presc_so_j45_sem_gravidade:
                if not ind_cod.startswith("[REVISAR"):
                    ind_cod = f"[REVISAR - ASMA SEM DESCRIÇÃO MODERADA/GRAVE NA PRESCRIÇÃO] {ind_cod}"
                pendencias.append(
                    "[Prescrição/Critério] Prescrição médica informa asma leve ou apenas CID J45 / asma sem especificar moderada/moderado ou grave — não autorizar para categoria (3)"
                )

        # Regra obrigatória 1: Vacina(s) solicitada(s) precisa(m) estar descrita(s) na prescrição médica
        # (Exceções únicas: usuário PrEP cat. 60 e COVID 5-11 anos cat. 59 com 2 cadernetas)
        txt_presc_aud = aud_linha.get("presc_texto_ocr", "")
        vacs_ia_aud = aud_linha.get("vacinas_descritas_prescricao")
        presc_ilegivel = bool(aud_linha.get("presc_ilegivel_ocr"))
        if (
            not eh_prep
            and not (eh_cat59_covid and eh_duas_cadernetas)
            and presc_nome_st != "DOC_ERRADO"
        ):
            if presc_ilegivel and vacs_ia_aud is None:
                if not imuno_cod.startswith("[REVISAR"):
                    imuno_cod = f"[REVISAR - PRESCRIÇÃO ILEGÍVEL: CONFIRMAR VACINA(S)] {imuno_cod}"
                pendencias.append(
                    "[Prescrição/Vacina] Prescrição manuscrita/ilegível ao OCR — não foi possível confirmar a(s) vacina(s) solicitada(s) descrita(s) na prescrição médica"
                )
            elif txt_presc_aud or vacs_ia_aud is not None:
                todas_v_presc, vacs_faltando_presc = _conferir_vacinas_na_prescricao(
                    imuno_cod, imuno_orig, txt_presc_aud, vacinas_descritas_ia=vacs_ia_aud
                )
                if not todas_v_presc:
                    falt_str = ", ".join(vacs_faltando_presc)
                    if not imuno_cod.startswith("[REVISAR"):
                        imuno_cod = f"[REVISAR - VACINA NÃO DESCRITA NA PRESCRIÇÃO] {imuno_cod}"
                    pendencias.append(
                        f"[Prescrição/Vacina] Vacina(s) solicitada(s) não descrita(s) na prescrição médica: {falt_str}"
                    )

        # Regra obrigatória 2: RN prematuro solicitando Hexa acelular precisa ter descrito na
        # prescrição médica IDADE GESTACIONAL e PESO ao nascimento (< 33 sem [até 32s6d] ou < 1500g)
        solicita_hexa = "hexa" in normalizar_texto(f"{imuno_cod} {imuno_orig}")
        eh_prematuro_ctx = bool(
            (ind_nums and (40 in ind_nums or 57 in ind_nums))
            or any(k in normalizar_texto(f"{ind_orig} {presc_ind_lida} {txt_presc_aud}") for k in ("prematur", "p07", "p 07"))
        )
        if solicita_hexa and eh_prematuro_ctx and presc_nome_st != "DOC_ERRADO":
            if presc_ilegivel and aud_linha.get("presc_ig_sem") is None and aud_linha.get("presc_peso_gramas") is None:
                if not ind_cod.startswith("[REVISAR"):
                    ind_cod = f"[REVISAR - PRESCRIÇÃO ILEGÍVEL: CONFIRMAR IG E PESO (HEXA)] {ind_cod}"
                pendencias.append(
                    "[Prescrição/Prematuridade] Prescrição ilegível ao OCR — confirmar visualmente idade gestacional (IG) e peso ao nascimento para Hexa (< 33 sem [até 32s6d] ou < 1500g)"
                )
            else:
                ig_sem_p = aud_linha.get("presc_ig_sem")
                peso_g_p = aud_linha.get("presc_peso_gramas")
                # Fallback para Gemini API se tiver prematuro_ig_texto / prematuro_peso_texto
                if ig_sem_p is None and aud_linha.get("prematuro_ig_texto"):
                    ig_sem_p = _extrair_ig_e_peso_prescricao(aud_linha["prematuro_ig_texto"])["ig_sem"]
                if peso_g_p is None and aud_linha.get("prematuro_peso_texto"):
                    peso_g_p = _extrair_ig_e_peso_prescricao(aud_linha["prematuro_peso_texto"])["peso_g"]

                if ig_sem_p is None and peso_g_p is None:
                    if not ind_cod.startswith("[REVISAR"):
                        ind_cod = f"[REVISAR - FALTA IG E PESO NA PRESCRIÇÃO (HEXA)] {ind_cod}"
                    pendencias.append(
                        "[Prescrição/Prematuridade] RN prematuro solicitando Hexa exige descrição da idade gestacional (IG) e do peso ao nascimento na prescrição (< 33 sem [até 32s6d] ou < 1500g)"
                    )
                elif ig_sem_p is None or peso_g_p is None:
                    faltando_med = "peso ao nascimento" if peso_g_p is None else "idade gestacional (IG)"
                    if not ind_cod.startswith("[REVISAR"):
                        ind_cod = f"[REVISAR - FALTA {faltando_med.upper()} NA PRESCRIÇÃO (HEXA)] {ind_cod}"
                    pendencias.append(
                        f"[Prescrição/Prematuridade] Prescrição não informa {faltando_med} — para solicitar Hexa em RN prematuro, é obrigatório constar IG e peso ao nascimento na prescrição (< 33 sem ou < 1500g)"
                    )
                elif not (int(ig_sem_p) < 33 or int(peso_g_p) < 1500):
                    ig_d_txt = aud_linha.get("presc_ig_texto") or f"{ig_sem_p} semanas"
                    p_d_txt = aud_linha.get("presc_peso_texto") or f"{peso_g_p}g"
                    if not ind_cod.startswith("[REVISAR"):
                        ind_cod = f"[REVISAR - PREMATURO FORA DO CRITÉRIO HEXA] {ind_cod}"
                    pendencias.append(
                        f"[Prescrição/Critério] RN prematuro com IG {ig_d_txt} e peso {p_d_txt} não atende ao critério da Hexa (< 33 sem [até 32s6d] ou < 1500g)"
                    )

        if presc_nome_st == "NOME_DIVERGENTE":
            ind_cod = f"[REVISAR - PRESCRIÇÃO DE OUTRO PACIENTE] {ind_cod}"
            pendencias.append(f"[Prescrição/Paciente] {resumo_anexo}")
        elif presc_nome_st == "DOC_ERRADO" and not trocar_links and not (eh_cat59_covid and eh_duas_cadernetas):
            ind_cod = f"[REVISAR - ANEXO PRESCRIÇÃO INVÁLIDO] {ind_cod}"
            pendencias.append(f"[Prescrição] {resumo_anexo}")
        elif presc_ind_st == "AUSENTE" and not eh_cat59_covid:
            ind_cod = f"[REVISAR - INDICAÇÃO AUSENTE NA PRESCRIÇÃO] {ind_cod}"
            pendencias.append("[Prescrição] Não informa indicação clínica nem CID no documento em anexo")
        elif presc_med_st == "AUSENTE" and not eh_cat59_covid:
            ind_cod = f"[REVISAR - SEM IDENTIFICAÇÃO DO MÉDICO/CRM] {ind_cod}"
            pendencias.append("[Prescrição] Sem nenhuma identificação do médico/CRM no documento")
        elif cad_st != "OK":
            pendencias.append(f"[Caderneta] {resumo_anexo}")
        elif parecer_anexo == "PENDENCIA":
            # Na categoria (59) com 2 cadernetas válidas do paciente, ignorar pendência genérica de ausência de prescrição
            ignorar_pend_59 = (
                eh_cat59_covid
                and eh_duas_cadernetas
                and cad_st == "OK"
                and presc_nome_st != "NOME_DIVERGENTE"
            )
            if not ignorar_pend_59 and not any(resumo_anexo in p for p in pendencias):
                pendencias.append(f"[Anexos] {resumo_anexo}")
        elif parecer_anexo == "ATENCAO":
            if resumo_anexo and not any(resumo_anexo.lower() in a.lower() for a in atencoes):
                atencoes.append(f"[Anexos] {resumo_anexo}")

    # Regra global de idade: paciente com 85 anos ou mais solicitando APENAS Pneumo 20 (independentemente da indicação)
    if idade_anos is not None and idade_anos >= 85 and solicita_apenas_pneumo20(imuno_orig, imuno_cod):
        tag_idade = f"[REVISAR - NEGADO: PACIENTE >= 85 ANOS ({idade_anos}a) - APENAS PNEUMO 20]"
        if tag_idade not in imuno_cod:
            imuno_cod = f"{tag_idade} {imuno_cod}"
        pendencias.insert(
            0,
            f"[Idade/Critério] Paciente com {idade_anos} anos (85 anos ou mais) solicitando apenas Pneumocócica 20 (VPC20) — negado: não precisa solicitar via este formulário",
        )

    # Deduplicar mantendo ordem
    pendencias = list(dict.fromkeys([p for p in pendencias if p]))
    atencoes = list(dict.fromkeys([a for a in atencoes if a]))

    if pendencias:
        partes = pendencias + atencoes
        return cs_cod, imuno_cod, ind_cod, trocar_links, "PENDENCIA", "PENDÊNCIA: " + " | ".join(partes)
    if atencoes:
        return cs_cod, imuno_cod, ind_cod, trocar_links, "ATENCAO", "ATENÇÃO: " + " | ".join(atencoes)
    return cs_cod, imuno_cod, ind_cod, trocar_links, "OK", "OK"


def _encontrar_coluna_marcador(hdr: list[str]) -> int | None:
    alvo = normalizar_texto(COLUNA_MARCADOR_ORIGINAL)
    for i, h in enumerate(hdr):
        if normalizar_texto(h) == alvo:
            return i
    return None


def _garantir_coluna_marcador_original(planilha, ws_orig, hdr_orig: list[str]) -> int:
    idx = _encontrar_coluna_marcador(hdr_orig)
    if idx is not None:
        return idx

    col_idx_0b = len(hdr_orig)
    if ws_orig.col_count < col_idx_0b + 1:
        ws_orig.resize(rows=ws_orig.row_count, cols=col_idx_0b + 1)

    celula_hdr = rowcol_to_a1(1, col_idx_0b + 1)
    ws_orig.update(range_name=celula_hdr, values=[[COLUNA_MARCADOR_ORIGINAL]], value_input_option="RAW")
    planilha.batch_update({
        "requests": [
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws_orig.id,
                        "startRowIndex": 0,
                        "endRowIndex": 1,
                        "startColumnIndex": col_idx_0b,
                        "endColumnIndex": col_idx_0b + 1,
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
        ]
    })
    return col_idx_0b


def _agrupar_intervalos_contiguos(linhas_1b: list[int]) -> list[tuple[int, int]]:
    ordenadas = sorted(set(linhas_1b))
    if not ordenadas:
        return []
    intervalos: list[tuple[int, int]] = []
    ini = fim = ordenadas[0]
    for ln in ordenadas[1:]:
        if ln == fim + 1:
            fim = ln
        else:
            intervalos.append((ini, fim))
            ini = fim = ln
    intervalos.append((ini, fim))
    return intervalos


def _marcar_linhas_original(planilha, ws_orig, col_marc_0b: int, linhas_1b: list[int], texto_marcador: str):
    if not linhas_1b:
        return

    intervalos = _agrupar_intervalos_contiguos(linhas_1b)
    updates = []
    reqs_fmt = []
    for ini, fim in intervalos:
        a1_ini = rowcol_to_a1(ini, col_marc_0b + 1)
        a1_fim = rowcol_to_a1(fim, col_marc_0b + 1)
        updates.append({
            "range": f"{a1_ini}:{a1_fim}",
            "values": [[texto_marcador] for _ in range(fim - ini + 1)],
        })
        reqs_fmt.append({
            "repeatCell": {
                "range": {
                    "sheetId": ws_orig.id,
                    "startRowIndex": ini - 1,
                    "endRowIndex": fim,
                    "startColumnIndex": col_marc_0b,
                    "endColumnIndex": col_marc_0b + 1,
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.90, "green": 0.97, "blue": 0.91},
                        "textFormat": {"bold": True, "foregroundColor": {"red": 0.12, "green": 0.45, "blue": 0.18}},
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)",
            }
        })

    ws_orig.batch_update(updates, value_input_option="RAW")
    planilha.batch_update({"requests": reqs_fmt})


def aplicar_formatacao_aba(
    planilha,
    ws_cod,
    num_cols: int,
    status_linhas: list[str],
    col_rel_0b: int,
    start_row_1b: int = 2,
    formatar_cabecalho: bool = False,
):
    sheet_id = ws_cod.id
    start_r0 = start_row_1b - 1
    end_r0 = start_r0 + len(status_linhas)
    reqs = []

    if formatar_cabecalho:
        reqs.extend([
            {
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": num_cols},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.85, "green": 0.91, "blue": 0.98},
                            "textFormat": {"bold": True},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat.bold)",
                }
            },
            {
                "updateSheetProperties": {
                    "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1}},
                    "fields": "gridProperties.frozenRowCount",
                }
            },
        ])

    if status_linhas:
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": start_r0, "endRowIndex": end_r0, "startColumnIndex": 0, "endColumnIndex": num_cols},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0},
                        "textFormat": {"bold": False, "italic": False, "foregroundColor": {"red": 0.0, "green": 0.0, "blue": 0.0}},
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)",
            }
        })

    for offset, st in enumerate(status_linhas):
        r0 = start_r0 + offset
        if st == "PENDENCIA":
            # Amarelo suave na linha + rosa claro com texto vermelho na coluna única de relatório
            reqs.append({
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": r0, "endRowIndex": r0 + 1, "startColumnIndex": 0, "endColumnIndex": col_rel_0b},
                    "cell": {"userEnteredFormat": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.78}}},
                    "fields": "userEnteredFormat.backgroundColor",
                }
            })
            reqs.append({
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": r0, "endRowIndex": r0 + 1, "startColumnIndex": col_rel_0b, "endColumnIndex": col_rel_0b + 1},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.99, "green": 0.89, "blue": 0.89},
                            "textFormat": {"bold": True, "foregroundColor": {"red": 0.72, "green": 0.11, "blue": 0.11}},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)",
                }
            })
        elif st == "ATENCAO":
            reqs.append({
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": r0, "endRowIndex": r0 + 1, "startColumnIndex": col_rel_0b, "endColumnIndex": col_rel_0b + 1},
                    "cell": {"userEnteredFormat": {"backgroundColor": {"red": 1.0, "green": 0.97, "blue": 0.86}}},
                    "fields": "userEnteredFormat.backgroundColor",
                }
            })
        else:
            reqs.append({
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": r0, "endRowIndex": r0 + 1, "startColumnIndex": col_rel_0b, "endColumnIndex": col_rel_0b + 1},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.90, "green": 0.97, "blue": 0.91},
                            "textFormat": {"bold": True, "foregroundColor": {"red": 0.12, "green": 0.45, "blue": 0.18}},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)",
                }
            })

    if reqs:
        planilha.batch_update({"requests": reqs})


def _ultima_linha_nao_vazia(linhas: list[list[str]]) -> int:
    for idx in range(len(linhas), 0, -1):
        if any(str(c).strip() for c in linhas[idx - 1]):
            return idx
    return 0


def marcar_existentes_na_original(dry_run: bool = False):
    """Cria a coluna marcadora na ORIGINAL (se faltar) e marca como 'Codificado' as linhas que já estão na CODIFICADO."""
    creds = obter_credenciais()
    cliente = gspread.authorize(creds)
    planilha = cliente.open_by_key(SPREADSHEET_ID)
    ws_orig = planilha.worksheet(ABA_ORIGINAL)
    ws_cod = planilha.worksheet(ABA_CODIFICADO)

    orig_rows = ws_orig.get_all_values()
    cod_rows = ws_cod.get_all_values()
    if len(orig_rows) < 2:
        print("A aba ORIGINAL não possui linhas de dados.")
        return

    hdr_orig = orig_rows[0]
    idx_nome = hdr_orig.index("Nome do paciente")
    idx_marc = _encontrar_coluna_marcador(hdr_orig)

    ultima_cod = _ultima_linha_nao_vazia(cod_rows)
    qtd_codificadas = max(0, ultima_cod - 1)
    if qtd_codificadas == 0:
        print("A aba CODIFICADO ainda não possui linhas codificadas para marcar.")
        return

    linhas_a_marcar: list[int] = []
    ja_marcadas = 0
    limite_linha = min(len(orig_rows), qtd_codificadas + 1)
    for num_linha in range(2, limite_linha + 1):
        r = orig_rows[num_linha - 1]
        nome = r[idx_nome].strip() if idx_nome < len(r) else ""
        if not nome:
            continue
        marc = r[idx_marc].strip() if (idx_marc is not None and idx_marc < len(r)) else ""
        if marc:
            ja_marcadas += 1
        else:
            linhas_a_marcar.append(num_linha)

    print(
        f"Conferência de linhas existentes: CODIFICADO tem {qtd_codificadas} caso(s) | "
        f"ORIGINAL já marcadas={ja_marcadas} | a marcar agora={len(linhas_a_marcar)}"
    )
    if not linhas_a_marcar:
        print("Nenhuma linha pendente de marcação na aba ORIGINAL.")
        return

    if dry_run:
        print(f"[DRY-RUN] Marcaria L{linhas_a_marcar[0]}..L{linhas_a_marcar[-1]} na coluna '{COLUNA_MARCADOR_ORIGINAL}' da aba ORIGINAL.")
        return

    col_marc_0b = _garantir_coluna_marcador_original(planilha, ws_orig, hdr_orig)
    _marcar_linhas_original(planilha, ws_orig, col_marc_0b, linhas_a_marcar, MARCADOR_CODIFICADO)
    print(
        f"[OK] Coluna '{COLUNA_MARCADOR_ORIGINAL}' atualizada na aba '{ABA_ORIGINAL}': "
        f"{len(linhas_a_marcar)} linha(s) marcada(s) como '{MARCADOR_CODIFICADO}' (L{linhas_a_marcar[0]}..L{linhas_a_marcar[-1]})."
    )


def _indexar_pacientes_existentes(cod_rows: list[list[str]]) -> dict[str, list[dict]]:
    """Indexa pacientes já presentes na aba CODIFICADO por nome normalizado para detecção de duplicatas."""
    indice: dict[str, list[dict]] = {}
    if len(cod_rows) < 2:
        return indice
    hdr = cod_rows[0]
    idx_nome = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("Nome do paciente")), -1)
    if idx_nome < 0:
        return indice
    idx_mae = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("Nome da mãe")), -1)
    idx_dn = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("Data de nascimento")), -1)
    idx_vac = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("Imunobiológicos solicitados")), -1)
    idx_id = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("ID GO.DATA")), -1)
    idx_st = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("STATUS ROBÔ")), -1)
    idx_cls = next((i for i, h in enumerate(hdr) if normalizar_texto(h) == normalizar_texto("CLASSIFICAÇÃO GO.DATA")), -1)

    for nl, r in enumerate(cod_rows[1:], start=2):
        nome_raw = r[idx_nome].strip() if idx_nome < len(r) else ""
        nome_norm = normalizar_texto(nome_raw)
        if not nome_norm:
            continue
        st_robo = r[idx_st].strip() if (idx_st >= 0 and idx_st < len(r)) else ""
        cls_gd = r[idx_cls].strip() if (idx_cls >= 0 and idx_cls < len(r)) else ""
        st_norm = normalizar_texto(st_robo)
        cls_norm = normalizar_texto(cls_gd)

        # Só considera possível duplicata se o pedido anterior já foi inserido no Go.Data e segue ativo
        # (AGUARDANDO ANÁLISE, Aprazado ou ainda sem classificação).
        # Pedidos não inseridos, Pendentes de informações, Negados ou Duplicados/excluídos permitem
        # redigitação livre com correção (pois o Go.Data não permite editar pendências).
        if not st_norm.startswith("inserido"):
            continue
        if cls_norm.startswith(("pendente", "negado", "duplicado", "nao localizado", "obito")):
            continue

        indice.setdefault(nome_norm, []).append({
            "linha": nl,
            "data_envio": r[0].strip() if r else "",
            "mae_norm": normalizar_texto(r[idx_mae]) if (idx_mae >= 0 and idx_mae < len(r)) else "",
            "dn_raw": r[idx_dn].strip() if (idx_dn >= 0 and idx_dn < len(r)) else "",
            "dn_norm": normalizar_texto(r[idx_dn]) if (idx_dn >= 0 and idx_dn < len(r)) else "",
            "vacinas": r[idx_vac].strip() if (idx_vac >= 0 and idx_vac < len(r)) else "",
            "id_godata": r[idx_id].strip() if (idx_id >= 0 and idx_id < len(r)) else "",
            "status_robo": st_robo,
            "cls_godata": cls_gd,
        })
    return indice


def _buscar_duplicata_paciente(
    indice_existentes: dict[str, list[dict]],
    nome: str,
    mae: str,
    dn: str,
) -> dict | None:
    """Detecta paciente já existente comparando Nome + Mãe (mesmo com erro na DN) ou Nome + DN."""
    nome_norm = normalizar_texto(nome)
    if not nome_norm:
        return None
    candidatos = indice_existentes.get(nome_norm)
    if not candidatos:
        return None
    mae_norm = normalizar_texto(mae)
    dn_norm = normalizar_texto(dn)
    for c in candidatos:
        if mae_norm and c["mae_norm"]:
            if mae_norm == c["mae_norm"] or difflib.SequenceMatcher(None, mae_norm, c["mae_norm"]).ratio() >= 0.85:
                return c
        if dn_norm and c["dn_norm"] and dn_norm == c["dn_norm"]:
            return c
    return None


def executar_triagem(dry_run: bool = False, atualizar_godata: bool = False, validar_downloads: bool = True):
    gd = carregar_listas_godata(forcar_atualizacao=atualizar_godata)
    unidades_gd, ind_by_num, imunos_by_num = montar_indices_godata(gd)
    auditoria_por_linha = carregar_auditoria_anexos()

    creds = obter_credenciais()
    cliente = gspread.authorize(creds)
    planilha = cliente.open_by_key(SPREADSHEET_ID)
    ws_orig = planilha.worksheet(ABA_ORIGINAL)
    ws_cod = planilha.worksheet(ABA_CODIFICADO)
    servico_drive = build("drive", "v3", credentials=creds, cache_discovery=False) if validar_downloads else None

    orig_rows = ws_orig.get_all_values()
    if len(orig_rows) < 2:
        raise ValueError("A aba ORIGINAL não possui linhas de dados.")

    cod_rows = ws_cod.get_all_values()
    ultima_linha_cod = _ultima_linha_nao_vazia(cod_rows)

    hdr_orig = orig_rows[0]
    idx_marc = _encontrar_coluna_marcador(hdr_orig)

    # Colunas padrão da ORIGINAL, excluindo a coluna de controle 'STATUS TRIAGEM'
    indices_base = [i for i in range(len(hdr_orig)) if i != idx_marc]
    hdr_base = [hdr_orig[i] for i in indices_base]

    idx_nome = hdr_base.index("Nome do paciente")
    idx_dn = next((i for i, h in enumerate(hdr_base) if normalizar_texto(h) == normalizar_texto("Data de nascimento")), -1)
    idx_mae = next((i for i, h in enumerate(hdr_base) if normalizar_texto(h) == normalizar_texto("Nome da mãe")), -1)
    idx_idade = next((i for i, h in enumerate(hdr_base) if normalizar_texto(h) == "idade"), -1)
    idx_cs = hdr_base.index("CS responsável pela solicitação")
    idx_imuno = hdr_base.index("Imunobiológicos solicitados")
    idx_ind = hdr_base.index("Indicação clínica")
    idx_med = hdr_base.index("Nome e CRM do médico solicitante")
    idx_esp = hdr_base.index("Especialidade do médico")
    idx_presc = next(i for i, h in enumerate(hdr_base) if normalizar_texto(h) == normalizar_texto("Anexar a prescrição médica"))
    idx_cad = hdr_base.index("Caderneta de vacina")

    # Alinhar sempre ao cabeçalho real da aba CODIFICADO até a coluna de relatório (preservando colunas manuais/robô à direita)
    if ultima_linha_cod > 0 and cod_rows and COLUNA_RELATORIO_FINAL in cod_rows[0]:
        col_rel_0b = cod_rows[0].index(COLUNA_RELATORIO_FINAL)
        novo_hdr = list(cod_rows[0][: col_rel_0b + 1])
    else:
        base_sem_status = [h for h in hdr_base if normalizar_texto(h) != normalizar_texto("STATUS ROBÔ")]
        novo_hdr = base_sem_status + [COLUNA_RELATORIO_FINAL]
        col_rel_0b = len(base_sem_status)

    mapa_idx_orig_por_norm = {normalizar_texto(h): i for i, h in enumerate(hdr_base)}
    indice_existentes = _indexar_pacientes_existentes(cod_rows)
    proxima_linha_cod_base = (ultima_linha_cod + 1) if ultima_linha_cod > 0 else 2

    novas_linhas_cod: list[list[str]] = []
    status_novas: list[str] = []
    linhas_orig_processadas: list[int] = []
    auditoria_alterada = False
    contadores = {
        "ja_codificadas": 0,
        "vazias": 0,
        "novas": 0,
        "OK": 0,
        "ATENCAO": 0,
        "PENDENCIA": 0,
        "links_trocados": 0,
        "duplicatas": 0,
    }

    for num_linha, r in enumerate(orig_rows[1:], start=2):
        rp_full = r + [""] * (len(hdr_orig) - len(r))
        rp = [rp_full[i] for i in indices_base]

        # Ignora linhas completamente vazias (sem nome de paciente)
        if not str(rp[idx_nome]).strip():
            contadores["vazias"] += 1
            continue

        # Ignora linhas já marcadas na coluna 'STATUS TRIAGEM' da aba ORIGINAL
        marc_val = str(rp_full[idx_marc]).strip() if idx_marc is not None else ""
        if marc_val:
            contadores["ja_codificadas"] += 1
            continue

        contadores["novas"] += 1
        aud_l = auditoria_por_linha.get(num_linha)
        if aud_l is None and servico_drive is not None:
            print(f"  Conferindo anexos da linha {num_linha} ({rp[idx_nome].strip()})...")
            aud_l = auditar_anexos_linha_automatico(
                servico_drive,
                num_linha,
                rp[idx_nome].strip(),
                rp[idx_ind],
                rp[idx_imuno],
                rp[idx_presc],
                rp[idx_cad],
            )
            auditoria_por_linha[num_linha] = aud_l
            auditoria_alterada = True
        dn_val = rp[idx_dn] if idx_dn >= 0 else ""
        mae_val = rp[idx_mae] if idx_mae >= 0 else ""
        idade_val = rp[idx_idade] if idx_idade >= 0 else ""
        cs_cod, imuno_cod, ind_cod, trocar_links, st_final, rel_unico = cruzar_todos_processos(
            rp[idx_cs], rp[idx_ind], rp[idx_imuno], rp[idx_med], rp[idx_esp],
            aud_l, unidades_gd, ind_by_num, imunos_by_num,
            dn_orig=dn_val, idade_orig=idade_val,
        )

        # Verificação de possível pedido duplicado (Nome + Mãe mesmo c/ DN diferente, ou Nome + DN)
        # Só alerta quando há registro ATIVO anterior (AGUARDANDO ANÁLISE / Aprazado) ou no mesmo lote;
        # redigitações após 'Pendente de informações', 'Negado' ou pedido não inserido passam normalmente.
        dup_ant = _buscar_duplicata_paciente(indice_existentes, rp[idx_nome], mae_val, dn_val)
        if dup_ant is not None:
            det_env = f", envio {dup_ant['data_envio']}" if dup_ant.get("data_envio") else ""
            det_dn = f", DN {dup_ant['dn_raw']}" if dup_ant.get("dn_raw") else ""
            det_id = f", ID Go.Data {dup_ant['id_godata']}" if dup_ant.get("id_godata") else ""
            det_cls = f", {dup_ant['cls_godata']}" if dup_ant.get("cls_godata") else ""
            det_vac = f", vacinas: {dup_ant['vacinas']}" if dup_ant.get("vacinas") else ""
            aviso_dup = (
                f"[Possível duplicata] Paciente já tem pedido ativo na CODIFICADO "
                f"(L{dup_ant['linha']}{det_env}{det_dn}{det_id}{det_cls}{det_vac}) — conferir se é duplicata "
                f"ou redigitação/nova vacina (se válido, liberar com 'ok' na SEGUNDA TRIAGEM)"
            )
            if st_final == "PENDENCIA":
                rel_unico = f"{rel_unico} | {aviso_dup}"
            elif st_final == "ATENCAO":
                rel_unico = f"PENDÊNCIA: {aviso_dup} | {rel_unico.removeprefix('ATENÇÃO: ').strip()}"
                st_final = "PENDENCIA"
            else:
                rel_unico = f"PENDÊNCIA: {aviso_dup}"
                st_final = "PENDENCIA"
            contadores["duplicatas"] += 1

        # Registra a linha atual no índice apenas se estiver apta/OK (evita bloquear reenvio se esta própria tiver pendência)
        nome_norm_atual = normalizar_texto(rp[idx_nome])
        if nome_norm_atual and st_final == "OK":
            indice_existentes.setdefault(nome_norm_atual, []).append({
                "linha": proxima_linha_cod_base + len(novas_linhas_cod),
                "data_envio": rp[0].strip() if rp else "",
                "mae_norm": normalizar_texto(mae_val),
                "dn_raw": dn_val.strip(),
                "dn_norm": normalizar_texto(dn_val),
                "vacinas": imuno_cod,
                "id_godata": "",
                "status_robo": "OK no mesmo lote",
                "cls_godata": "",
            })

        link_presc = rp[idx_presc]
        link_cad = rp[idx_cad]
        if trocar_links:
            link_presc, link_cad = link_cad, link_presc
            contadores["links_trocados"] += 1

        rp_cod = list(rp)
        rp_cod[idx_cs] = cs_cod
        rp_cod[idx_imuno] = imuno_cod
        rp_cod[idx_ind] = ind_cod
        rp_cod[idx_presc] = link_presc
        rp_cod[idx_cad] = link_cad

        nova_linha: list[str] = []
        for col_idx, h_dest in enumerate(novo_hdr):
            h_norm = normalizar_texto(h_dest)
            if col_idx == col_rel_0b:
                nova_linha.append(rel_unico)
            elif h_norm == normalizar_texto("STATUS ROBÔ"):
                nova_linha.append("")
            elif h_norm in mapa_idx_orig_por_norm:
                nova_linha.append(rp_cod[mapa_idx_orig_por_norm[h_norm]])
            else:
                nova_linha.append("")

        novas_linhas_cod.append(nova_linha)
        status_novas.append(st_final)
        linhas_orig_processadas.append(num_linha)
        contadores[st_final] += 1

    print(
        f"Triagem incremental concluída | Já codificadas (ignoradas)={contadores['ja_codificadas']} | "
        f"Novas={contadores['novas']} (OK={contadores['OK']}, ATENÇÃO={contadores['ATENCAO']}, "
        f"PENDÊNCIA={contadores['PENDENCIA']}, Duplicatas={contadores['duplicatas']}, Links desinvertidos={contadores['links_trocados']})"
    )

    if not novas_linhas_cod:
        print(f"Nenhuma linha nova pendente na aba '{ABA_ORIGINAL}'. Nada a alterar.")
        return

    if dry_run:
        print(
            f"[DRY-RUN] Anexaria {len(novas_linhas_cod)} linha(s) nova(s) ao final da aba '{ABA_CODIFICADO}' "
            f"(ORIGINAL L{linhas_orig_processadas[0]}..L{linhas_orig_processadas[-1]}). Nenhuma alteração foi gravada."
        )
        return

    if ultima_linha_cod == 0:
        linha_inicio_cod = 2
        matriz_escrita = [novo_hdr] + novas_linhas_cod
        range_escrita = "A1"
        formatar_hdr = True
    else:
        linha_inicio_cod = ultima_linha_cod + 1
        matriz_escrita = novas_linhas_cod
        range_escrita = f"A{linha_inicio_cod}"
        formatar_hdr = False

    linhas_necessarias = linha_inicio_cod + len(novas_linhas_cod) + 10
    colunas_necessarias = max(ws_cod.col_count, len(novo_hdr))
    if ws_cod.row_count < linhas_necessarias or ws_cod.col_count < colunas_necessarias:
        ws_cod.resize(rows=max(ws_cod.row_count, linhas_necessarias), cols=colunas_necessarias)

    ws_cod.update(range_name=range_escrita, values=matriz_escrita, value_input_option="RAW")
    aplicar_formatacao_aba(
        planilha,
        ws_cod,
        num_cols=len(novo_hdr),
        status_linhas=status_novas,
        col_rel_0b=col_rel_0b,
        start_row_1b=linha_inicio_cod,
        formatar_cabecalho=formatar_hdr,
    )

    col_marc_0b = _garantir_coluna_marcador_original(planilha, ws_orig, hdr_orig)
    carimbo = f"{MARCADOR_CODIFICADO} - {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    _marcar_linhas_original(planilha, ws_orig, col_marc_0b, linhas_orig_processadas, carimbo)
    if auditoria_alterada:
        salvar_auditoria_anexos(auditoria_por_linha)

    linha_fim_cod = linha_inicio_cod + len(novas_linhas_cod) - 1
    print(
        f"[OK] {len(novas_linhas_cod)} linha(s) nova(s) anexada(s) na aba '{ABA_CODIFICADO}' "
        f"(L{linha_inicio_cod}..L{linha_fim_cod}) e marcada(s) na aba '{ABA_ORIGINAL}' como '{carimbo}'!"
    )


def main():
    parser = argparse.ArgumentParser(description="Triagem e codificação incremental da planilha CRIE (aba ORIGINAL -> aba CODIFICADO).")
    parser.add_argument("--dry-run", action="store_true", help="Simula a triagem sem gravar na planilha.")
    parser.add_argument("--marcar-existentes", action="store_true", help="Marca na ORIGINAL as linhas que já constam na aba CODIFICADO.")
    parser.add_argument("--atualizar-godata", action="store_true", help="Renova o cache local das listas oficiais do Go.Data.")
    parser.add_argument("--sem-anexos", action="store_true", help="Pula a conferência automática de prescrição/caderneta no Drive.")
    args = parser.parse_args()
    if args.marcar_existentes:
        marcar_existentes_na_original(dry_run=args.dry_run)
        return
    executar_triagem(
        dry_run=args.dry_run,
        atualizar_godata=args.atualizar_godata,
        validar_downloads=not args.sem_anexos,
    )


if __name__ == "__main__":
    main()
