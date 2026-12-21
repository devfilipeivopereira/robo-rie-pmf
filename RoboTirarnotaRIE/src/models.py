"""Modelos de dados do RoboTirarnotaRIE."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class VaccineEntry:
    """Representa um bloco de 4 colunas de vacina na planilha Google."""

    slot_index: int  # 1, 2, 3, ...
    col_vacina: int  # índice 1-based da coluna na planilha
    col_dose: int
    col_status: int
    col_nota: int
    vacina: str
    dose: str
    status: str
    nota: str = ""

    @property
    def status_normalizado(self) -> str:
        return self.status.strip().lower()

    @property
    def is_autorizada(self) -> bool:
        return self.status_normalizado == "autorizada"

    @property
    def is_negada(self) -> bool:
        return self.status_normalizado == "negada"

    @property
    def is_dose_aplicada(self) -> bool:
        return self.status_normalizado.startswith("dose ap")

    @property
    def is_pendente_envio(self) -> bool:
        """Pendente quando tem vacina e status preenchidos e Nº da NOTA vazio."""
        return bool(self.vacina.strip() and self.status.strip() and not self.nota.strip())


@dataclass
class PatientRow:
    """Representa uma linha de paciente na planilha Google."""

    row_number: int  # número real da linha na planilha (1-based)
    carimbo: str
    nome: str
    data_nascimento: str
    cs: str
    evoluido: bool
    feito_por: str
    vaccines: list[VaccineEntry] = field(default_factory=list)
    selected: bool = True

    @property
    def pending_vaccines(self) -> list[VaccineEntry]:
        return [v for v in self.vaccines if v.is_pendente_envio]

    @property
    def has_pending(self) -> bool:
        return self.evoluido and len(self.pending_vaccines) > 0


@dataclass
class D2Record:
    """Registro de continuidade de esquema (D2) importado de .xlsx/.csv (ex.: Celk Saúde)."""

    paciente: str
    data_nascimento: str
    tipo_vacina: str
    data_aplicacao: str
    dose: str
    cs: str = ""
    selected: bool = True


@dataclass
class VaccineMapping:
    """Regra De/Para entre nome na planilha/D2 e o insumo oficial do SIES."""

    nome_planilha: str
    precisa_nota_sies: bool
    sies_insumo: str = ""
    sies_unidade: str = ""
    doses_por_frasco: int = 1
    aliases: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "nome_planilha": self.nome_planilha,
            "precisa_nota_sies": self.precisa_nota_sies,
            "sies_insumo": self.sies_insumo,
            "sies_unidade": self.sies_unidade,
            "doses_por_frasco": self.doses_por_frasco,
            "aliases": self.aliases,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VaccineMapping":
        return cls(
            nome_planilha=str(data.get("nome_planilha", "")).strip(),
            precisa_nota_sies=bool(data.get("precisa_nota_sies", False)),
            sies_insumo=str(data.get("sies_insumo", "")).strip(),
            sies_unidade=str(data.get("sies_unidade", "")).strip(),
            doses_por_frasco=max(1, int(data.get("doses_por_frasco", 1) or 1)),
            aliases=[str(a).strip() for a in data.get("aliases", []) if str(a).strip()],
        )


@dataclass
class CSMapping:
    """Regra De/Para entre nome do CS na planilha, código no SIES e e-mails de destino."""

    nome_planilha: str
    sies_codigo: str
    sies_nome: str
    emails: str = ""

    @property
    def email_list(self) -> list[str]:
        raw = self.emails.replace(";", ",")
        return [e.strip() for e in raw.split(",") if e.strip()]

    def to_dict(self) -> dict:
        return {
            "nome_planilha": self.nome_planilha,
            "sies_codigo": self.sies_codigo,
            "sies_nome": self.sies_nome,
            "emails": self.emails,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CSMapping":
        return cls(
            nome_planilha=str(data.get("nome_planilha", "")).strip(),
            sies_codigo=str(data.get("sies_codigo", "")).strip(),
            sies_nome=str(data.get("sies_nome", "")).strip(),
            emails=str(data.get("emails", "")).strip(),
        )


@dataclass
class SiesDoseItem:
    """Item consolidado (Planilha + D2) pronto para emitir nota no SIES."""

    nome_exibicao: str
    sies_insumo: str
    sies_unidade: str
    qtd_planilha: int
    qtd_d2: int
    doses_por_frasco: int = 1

    @property
    def qtd_total(self) -> int:
        return self.qtd_planilha + self.qtd_d2


@dataclass
class BatchPlan:
    """Plano completo de um lote de envio para 1 CS."""

    cs_name: str
    sies_codigo: str
    sies_nome: str
    recipients: list[str]
    patients: list[PatientRow]
    d2_records: list[D2Record]
    sies_items: list[SiesDoseItem]
    warnings: list[str] = field(default_factory=list)
    unmapped_vaccines: list[str] = field(default_factory=list)

    @property
    def requires_sies_note(self) -> bool:
        return len(self.sies_items) > 0

    @property
    def total_doses_sies(self) -> int:
        return sum(item.qtd_total for item in self.sies_items)


@dataclass
class SiesResult:
    """Resultado da emissão de nota no SIES."""

    cd_pedido: str
    dt_pedido: str
    cd_nfm: str
    pdf_path: Optional[str] = None
    printed: bool = False
