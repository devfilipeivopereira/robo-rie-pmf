"""Gerenciamento de configurações locais, catálogo SIES e mapeamentos De/Para."""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from .models import CSMapping, VaccineMapping


def get_app_dir() -> Path:
    """Diretório base gravável (ao lado do .exe quando empacotado, ou raiz do projeto)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_dir() -> Path:
    """Diretório de recursos embutidos (suporta PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def normalize_text(text: str) -> str:
    """Remove acentos, converte para maiúsculas e normaliza espaços."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    no_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_accents).strip().upper()


def derive_short_cs_name(sies_name: str) -> str:
    """Converte 'CS ABRAAO/FLORIANOPOLIS/SC' em 'ABRAAO' para bater com a planilha."""
    name = normalize_text(sies_name)
    name = re.sub(r"/FLORIANOPOLIS/SC$", "", name)
    name = re.sub(r"\s*-\s*FLORIANOPOLIS/SC$", "", name)
    name = re.sub(r"/SC$", "", name)
    for prefix in ("PSF CS ", "CS II ", "CS ", "CENTRO DE SAUDE ", "PS "):
        if name.startswith(prefix):
            name = name[len(prefix) :]
            break
    return name.strip()


DEFAULT_VACCINES: list[dict[str, Any]] = [
    {
        "nome_planilha": "Hep A",
        "precisa_nota_sies": True,
        "sies_insumo": "VACINA HEPATITE A ADULTO - 01 DOSE",
        "sies_unidade": "FRASCO",
        "doses_por_frasco": 1,
        "aliases": [
            "Hepatite A",
            "Hep A",
            "HEP A ADULTO",
            "VACINA HEPATITE A ADULTO",
            "VACINA HEPATITE A ADULTO - 01 DOSE",
            "VACINA HEPATITE A",
        ],
    },
    {
        "nome_planilha": "HIB",
        "precisa_nota_sies": True,
        "sies_insumo": "VACINA HIB - 01 DOSE",
        "sies_unidade": "FRASCO",
        "doses_por_frasco": 1,
        "aliases": [
            "HIB",
            "VACINA HIB",
            "VACINA HIB - 01 DOSE",
            "HAEMOPHILUS INFLUENZAE B",
        ],
    },
    {
        "nome_planilha": "Hexa",
        "precisa_nota_sies": True,
        "sies_insumo": "VACINA HEXA ACELULAR (DTPA/HB/VIP/HIB) - 01 DOSE",
        "sies_unidade": "SERINGA",
        "doses_por_frasco": 1,
        "aliases": [
            "Hexa",
            "Hexavalente",
            "HEXA ACELULAR",
            "VACINA HEXA ACELULAR",
            "VACINA HEXA ACELULAR (DTPA/HB/VIP/HIB) - 01 DOSE",
        ],
    },
    {
        "nome_planilha": "Mpox",
        "precisa_nota_sies": True,
        "sies_insumo": "VACINA VARÍOLA SÍMIA (ATENUADA) - 01 DOSE 0,5 ML",
        "sies_unidade": "FRASCO",
        "doses_por_frasco": 1,
        "aliases": [
            "Mpox",
            "MPOX",
            "VARIOLA SIMIA",
            "VACINA VARIOLA SIMIA",
            "VACINA VARÍOLA SÍMIA (ATENUADA) - 01 DOSE 0,5 ML",
        ],
    },
    {
        "nome_planilha": "Covid",
        "precisa_nota_sies": True,
        "sies_insumo": "VACINA COVID-19-RNAM, MODERNA (SPIKEVAX) - 0,5 ML UNIDOSE",
        "sies_unidade": "SERINGA",
        "doses_por_frasco": 1,
        "aliases": [
            "Covid",
            "Covid 5a",
            "Covid 12+",
            "COVID-19",
            "SARS-COV2",
            "SPIKEVAX",
            "MODERNA",
        ],
    },
    {
        "nome_planilha": "HPV",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["HPV", "HPV4", "VACINA HPV", "VACINA HPV QUADRIVALENTE"],
    },
    {
        "nome_planilha": "Pneumo 20",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["Pneumo 20", "PNEUMO 20", "VPC20", "VACINA PNEUMO 20"],
    },
    {
        "nome_planilha": "Meningo ACWY",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["Meningo ACWY", "MENINGO ACWY", "ACWY", "VACINA MENINGO ACWY"],
    },
    {
        "nome_planilha": "Varicela",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["Varicela", "VARICELA", "VACINA VARICELA"],
    },
    {
        "nome_planilha": "VSR",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["VSR", "VACINA VSR", "VIRUS SINCICIAL RESPIRATORIO"],
    },
    {
        "nome_planilha": "dTpa",
        "precisa_nota_sies": False,
        "sies_insumo": "",
        "sies_unidade": "",
        "doses_por_frasco": 1,
        "aliases": ["dTpa", "dTpa (a)", "DTPA", "VACINA DTPA"],
    },
]


class ConfigManager:
    """Lê e grava config/settings.json e carrega o catálogo oficial do SIES."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.app_dir = base_dir or get_app_dir()
        self.resource_dir = base_dir or get_resource_dir()
        self.config_dir = self.app_dir / "config"
        self.config_path = self.config_dir / "settings.json"
        self.catalog_path = self.resource_dir / "data" / "sies_catalogo.json"
        self.catalog = self._load_catalog()
        self.data = self._load_or_create_settings()

    def _load_catalog(self) -> dict[str, Any]:
        if self.catalog_path.exists():
            return json.loads(self.catalog_path.read_text(encoding="utf-8"))
        fallback = self.app_dir / "data" / "sies_catalogo.json"
        if fallback.exists():
            return json.loads(fallback.read_text(encoding="utf-8"))
        return {"solicitantes": [], "insumos": []}

    def _default_cs_list(self) -> list[dict[str, str]]:
        result: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in self.catalog.get("solicitantes", []):
            code = str(item.get("value", "")).strip()
            sies_name = str(item.get("text", "")).strip()
            if not code or not sies_name:
                continue
            short = derive_short_cs_name(sies_name)
            if short in seen:
                short = normalize_text(sies_name)
            seen.add(short)
            result.append(
                {
                    "nome_planilha": short,
                    "sies_codigo": code,
                    "sies_nome": sies_name,
                    "emails": "",
                }
            )
        return result

    def _defaults(self) -> dict[str, Any]:
        return {
            "google_sheets": {
                "spreadsheet_id": os.environ.get("SPREADSHEET_ID", ""),
                "worksheet_name": "",
                "service_account_path": "credentials/service_account.json",
            },
            "email": {
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 587,
                "sender_name": "Imunização — EAPV e RIE",
                "sender_email": os.environ.get("SMTP_SENDER_EMAIL", ""),
                "app_password": "",
                "subject_template": "nomes pctes imunos especiais",
                "footer_note": "* FAVOR CONFERIR AS AUTORIZAÇÕES E LIBERAÇÕES DAS VACINAS NOS PRONTUÁRIOS DOS PACIENTES.",
                "signature": "Atenciosamente,\nEquipe de Imunização",
                "cc_emails": "",
            },
            "sies": {
                "url": "http://sies.saude.gov.br/senha.asp",
                "username": "",
                "password": "",
                "cd_entidade_origem": "12277",
                "justificativa_code": "27",
                "tipo_movimento_code": "13",
                "tipo_transporte_code": "2",
                "default_obs_nfm": "Nomes dos pacientes enviados por e-mail.",
                "assisted_mode": True,
                "auto_print": True,
                "timeout_seconds": 90,
                "pdf_dir": "notas_pdf",
            },
            "vaccines": DEFAULT_VACCINES,
            "cs_list": self._default_cs_list(),
        }

    def _load_or_create_settings(self) -> dict[str, Any]:
        defaults = self._defaults()
        if not self.config_path.exists():
            return defaults
        try:
            loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return defaults

        # Mescla chaves ausentes com defaults para manter compatibilidade em upgrades
        for section in ("google_sheets", "email", "sies"):
            merged = dict(defaults[section])
            merged.update(loaded.get(section, {}))
            loaded[section] = merged
        if not loaded.get("vaccines"):
            loaded["vaccines"] = defaults["vaccines"]
        if not loaded.get("cs_list"):
            loaded["cs_list"] = defaults["cs_list"]
        return loaded

    def save(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def resolve_path(self, rel_or_abs: str) -> Path:
        p = Path(rel_or_abs)
        if p.is_absolute():
            return p
        return (self.app_dir / p).resolve()

    def get_vaccines(self) -> list[VaccineMapping]:
        return [VaccineMapping.from_dict(v) for v in self.data.get("vaccines", [])]

    def set_vaccines(self, vaccines: list[VaccineMapping]) -> None:
        self.data["vaccines"] = [v.to_dict() for v in vaccines]
        self.save()

    def get_cs_mappings(self) -> list[CSMapping]:
        return [CSMapping.from_dict(c) for c in self.data.get("cs_list", [])]

    def set_cs_mappings(self, cs_list: list[CSMapping]) -> None:
        self.data["cs_list"] = [c.to_dict() for c in cs_list]
        self.save()

    def find_vaccine_mapping(self, raw_name: str) -> VaccineMapping | None:
        """Busca uma vacina pelo nome exato, alias exato ou correspondência normalizada."""
        target = normalize_text(raw_name)
        if not target:
            return None
        vaccines = self.get_vaccines()
        # 1. Correspondência exata em nome_planilha ou aliases
        for vm in vaccines:
            if normalize_text(vm.nome_planilha) == target:
                return vm
            for alias in vm.aliases:
                if normalize_text(alias) == target:
                    return vm
        # 2. Correspondência por substring controlada (ex.: "Covid 5a" -> "Covid", "Meningo ACWY (ref)" -> "Meningo ACWY")
        # Ordena por tamanho decrescente para evitar falso positivo de sigla curta
        candidates: list[tuple[int, VaccineMapping]] = []
        for vm in vaccines:
            terms = [vm.nome_planilha, *vm.aliases]
            for term in terms:
                nt = normalize_text(term)
                if len(nt) >= 3 and (nt in target or target in nt):
                    candidates.append((len(nt), vm))
        if candidates:
            candidates.sort(key=lambda pair: pair[0], reverse=True)
            return candidates[0][1]
        return None

    def find_cs_mapping(self, raw_cs_name: str) -> CSMapping | None:
        """Encontra o CS cadastrado comparando nome normalizado da planilha ou do SIES."""
        target = normalize_text(raw_cs_name)
        if not target:
            return None
        short_target = derive_short_cs_name(raw_cs_name)
        cs_list = self.get_cs_mappings()
        for cs in cs_list:
            if normalize_text(cs.nome_planilha) == target:
                return cs
            if derive_short_cs_name(cs.nome_planilha) == short_target:
                return cs
            if derive_short_cs_name(cs.sies_nome) == short_target:
                return cs
        for cs in cs_list:
            n_plan = normalize_text(cs.nome_planilha)
            n_sies = normalize_text(cs.sies_nome)
            if short_target and (short_target in n_plan or short_target in n_sies):
                return cs
        return None

    def get_sies_insumos_catalog(self) -> list[dict[str, str]]:
        return list(self.catalog.get("insumos", []))

    def get_sies_solicitantes_catalog(self) -> list[dict[str, str]]:
        return list(self.catalog.get("solicitantes", []))
