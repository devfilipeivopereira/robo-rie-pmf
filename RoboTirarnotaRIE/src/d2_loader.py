"""Leitor de planilhas .xlsx / .csv de doses aplicadas (continuidade de esquema D2 — ex.: Celk Saúde)."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .config_manager import normalize_text
from .models import D2Record


def _format_cell_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y")
    if isinstance(val, date):
        return val.strftime("%d/%m/%Y")
    return str(val).strip()


def _detect_columns(headers: list[str]) -> dict[str, int]:
    """Mapeia os índices 0-based das colunas esperadas no relatório de D2."""
    norm = [normalize_text(h) for h in headers]

    def match(candidates: tuple[str, ...]) -> int:
        # 1. Igualdade exata
        for idx, h in enumerate(norm):
            if h in candidates:
                return idx
        # 2. Substring
        for idx, h in enumerate(norm):
            if any(c in h for c in candidates):
                return idx
        return -1

    return {
        "paciente": match(("PACIENTE", "NOME DO PACIENTE", "NOME", "USUARIO", "CIDADAO")),
        "data_nascimento": match(("DATA NASCIMENTO", "DATA DE NASCIMENTO", "DT NASCIMENTO", "NASCIMENTO", "DN")),
        "tipo_vacina": match(("TIPO DE VACINA", "VACINA", "IMUNOBIOLOGICO", "IMUNO", "INSUMO")),
        "data_aplicacao": match(("DATA DA APLICACAO", "DATA APLICACAO", "DT APLICACAO", "APLICACAO", "DATA DOSE")),
        "dose": match(("DOSE", "ESQUEMA", "DS")),
        "cs": match(("CS", "UNIDADE", "UNIDADE DE SAUDE", "ESTABELECIMENTO", "SALA", "LOCAL")),
    }


def _find_header_row(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    """Encontra automaticamente a linha de cabeçalho (suporta relatórios com título nas primeiras linhas)."""
    best_idx = 0
    best_map: dict[str, int] = {}
    best_score = -1

    for idx, row in enumerate(rows[:15]):
        mapping = _detect_columns(row)
        score = sum(1 for k, v in mapping.items() if v >= 0)
        if mapping["paciente"] >= 0 and mapping["tipo_vacina"] >= 0:
            score += 3
        if score > best_score:
            best_score = score
            best_idx = idx
            best_map = mapping

    return best_idx, best_map


def parse_d2_table(rows: list[list[str]]) -> tuple[list[D2Record], bool, list[str]]:
    """
    Converte matriz de células em lista de D2Record.
    Retorna: (records, has_cs_column, headers_encontrados).
    """
    if not rows:
        return [], False, []

    header_idx, col_map = _find_header_row(rows)
    headers = rows[header_idx]
    has_cs = col_map.get("cs", -1) >= 0

    if col_map["paciente"] < 0 or col_map["tipo_vacina"] < 0:
        raise ValueError(
            "Não foi possível identificar as colunas obrigatórias ('Paciente' e 'Tipo de Vacina') "
            f"no arquivo de D2. Cabeçalhos lidos: {headers}"
        )

    def get(row: list[str], key: str) -> str:
        idx = col_map.get(key, -1)
        if idx < 0 or idx >= len(row):
            return ""
        return row[idx].strip()

    records: list[D2Record] = []
    for row in rows[header_idx + 1 :]:
        paciente = get(row, "paciente")
        tipo_vacina = get(row, "tipo_vacina")
        if not paciente and not tipo_vacina:
            continue
        if not paciente:
            continue
        records.append(
            D2Record(
                paciente=paciente,
                data_nascimento=get(row, "data_nascimento"),
                tipo_vacina=tipo_vacina,
                data_aplicacao=get(row, "data_aplicacao"),
                dose=get(row, "dose"),
                cs=get(row, "cs"),
            )
        )
    return records, has_cs, headers


def load_d2_file(file_path: Path) -> tuple[list[D2Record], bool, list[str]]:
    """Carrega relatório de D2 a partir de arquivo .xlsx ou .csv."""
    suffix = file_path.suffix.lower()
    rows: list[list[str]] = []

    if suffix in {".xlsx", ".xlsm"}:
        import openpyxl

        wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        ws = wb.active
        for raw_row in ws.iter_rows(values_only=True):
            rows.append([_format_cell_value(cell) for cell in raw_row])
        wb.close()
    elif suffix in {".csv", ".txt"}:
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = file_path.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError(f"Não foi possível decodificar o arquivo CSV: {file_path}")

        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","

        reader = csv.reader(text.splitlines(), delimiter=delimiter)
        for raw_row in reader:
            rows.append([cell.strip() for cell in raw_row])
    else:
        raise ValueError(f"Formato não suportado: '{suffix}'. Utilize .xlsx ou .csv.")

    return parse_d2_table(rows)
