"""Integração com Google Sheets (leitura de pendentes e atualização em lote)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config_manager import normalize_text
from .models import PatientRow, VaccineEntry


def col_index_to_letter(col_idx: int) -> str:
    """Converte índice de coluna 1-based (1=A, 27=AA) em letra A1."""
    result = ""
    n = col_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def is_truthy_checkbox(value: Any) -> bool:
    """Interpreta valores de checkbox do Google Sheets (TRUE, VERDADEIRO, SIM, X)."""
    if isinstance(value, bool):
        return value
    norm = normalize_text(str(value or ""))
    return norm in {"TRUE", "VERDADEIRO", "SIM", "YES", "1", "X", "OK"}


def detect_vaccine_slots(headers: list[str]) -> list[tuple[int, int, int, int, int]]:
    """
    Detecta automaticamente os blocos de 4 colunas de vacinas:
    (slot_index, col_vacina, col_dose, col_status, col_nota) — índices 1-based.
    """
    slots: list[tuple[int, int, int, int, int]] = []
    norm_headers = [normalize_text(h) for h in headers]

    slot_num = 1
    i = 0
    while i < len(norm_headers):
        h = norm_headers[i]
        if h.startswith("VACINA") and "STATUS" not in h:
            col_v = i + 1
            col_d = i + 2
            col_s = i + 3
            col_n = i + 4
            # Confirma se a coluna seguinte é DOSE ou STATUS
            if i + 2 < len(norm_headers) and "STATUS" in norm_headers[i + 1]:
                # Layout alternativo sem coluna DOSE (3 colunas)
                col_d = 0
                col_s = i + 2
                col_n = i + 3
                slots.append((slot_num, col_v, col_d, col_s, col_n))
                slot_num += 1
                i += 3
                continue
            slots.append((slot_num, col_v, col_d, col_s, col_n))
            slot_num += 1
            i += 4
            continue
        i += 1

    # Fallback para o layout oficial conhecido (G-J, K-N, O-R, S-V, W-Z, AA-AD)
    if not slots:
        for idx in range(6):
            base = 7 + idx * 4
            slots.append((idx + 1, base, base + 1, base + 2, base + 3))
    return slots


def parse_sheet_rows(all_values: list[list[str]]) -> list[PatientRow]:
    """Converte todas as linhas da aba do Google Sheets em objetos PatientRow."""
    if not all_values:
        return []

    headers = all_values[0]
    norm_headers = [normalize_text(h) for h in headers]

    def find_col(keywords: tuple[str, ...], default_1based: int) -> int:
        for idx, h in enumerate(norm_headers, start=1):
            if any(k in h for k in keywords):
                return idx
        return default_1based

    col_carimbo = find_col(("CARIMBO", "DATA/HORA"), 1)
    col_nome = find_col(("NOME DO PACIENTE", "PACIENTE"), 2)
    col_dn = find_col(("DATA DE NASCIMENTO", "NASCIMENTO"), 3)
    col_cs = find_col(("CS RESPONSAVEL", "UNIDADE", "CS"), 4)
    col_evoluido = find_col(("EVOLUIDO",), 5)
    col_feito_por = find_col(("FEITO POR", "RESPONSAVEL"), 6)

    slots = detect_vaccine_slots(headers)

    def get_cell(row: list[str], col_1based: int) -> str:
        if col_1based <= 0 or col_1based > len(row):
            return ""
        return str(row[col_1based - 1]).strip()

    patients: list[PatientRow] = []
    for row_num, row in enumerate(all_values[1:], start=2):
        nome = get_cell(row, col_nome)
        cs = get_cell(row, col_cs)
        if not nome and not cs:
            continue

        vaccines: list[VaccineEntry] = []
        for slot_idx, cv, cd, cs_col, cn in slots:
            vac_val = get_cell(row, cv)
            dose_val = get_cell(row, cd)
            status_val = get_cell(row, cs_col)
            nota_val = get_cell(row, cn)
            if vac_val or status_val or nota_val:
                vaccines.append(
                    VaccineEntry(
                        slot_index=slot_idx,
                        col_vacina=cv,
                        col_dose=cd,
                        col_status=cs_col,
                        col_nota=cn,
                        vacina=vac_val,
                        dose=dose_val,
                        status=status_val,
                        nota=nota_val,
                    )
                )

        patients.append(
            PatientRow(
                row_number=row_num,
                carimbo=get_cell(row, col_carimbo),
                nome=nome,
                data_nascimento=get_cell(row, col_dn),
                cs=cs,
                evoluido=is_truthy_checkbox(get_cell(row, col_evoluido)),
                feito_por=get_cell(row, col_feito_por),
                vaccines=vaccines,
            )
        )
    return patients


def build_sheet_updates(patients: list[PatientRow], nota_marker: str) -> list[dict[str, Any]]:
    """
    Gera a lista de atualizações A1 para o batch_update do Google Sheets:
    - Preenche Nº da NOTA com `nota_marker` (número da NFM ou 'X') em todas as vacinas pendentes.
    - Altera STATUS DA VACINA de 'Autorizada' -> 'Dose enviada' (mantendo Negada e Dose aplicada).
    """
    marker = nota_marker.strip()
    if not marker:
        raise ValueError("O marcador de nota (número da NFM ou 'X') não pode estar vazio.")

    updates: list[dict[str, Any]] = []
    for patient in patients:
        if not patient.selected:
            continue
        for entry in patient.pending_vaccines:
            nota_cell = f"{col_index_to_letter(entry.col_nota)}{patient.row_number}"
            updates.append({"range": nota_cell, "values": [[marker]]})

            if entry.is_autorizada:
                status_cell = f"{col_index_to_letter(entry.col_status)}{patient.row_number}"
                updates.append({"range": status_cell, "values": [["Dose enviada"]]})
    return updates


class GoogleSheetsService:
    """Cliente Google Sheets via Service Account JSON."""

    SCOPES = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.readonly",
    ]

    def __init__(
        self,
        service_account_path: Path,
        spreadsheet_id: str,
        worksheet_name: str = "",
    ) -> None:
        self.service_account_path = service_account_path
        self.spreadsheet_id = spreadsheet_id.strip()
        self.worksheet_name = worksheet_name.strip()

    def _open_worksheet(self):
        if not self.service_account_path.exists():
            raise FileNotFoundError(
                f"Arquivo de credenciais não encontrado: {self.service_account_path}\n"
                "Coloque o JSON da Service Account na pasta 'credentials/' ou selecione o arquivo em Configurações."
            )
        if not self.spreadsheet_id:
            raise ValueError("ID da planilha do Google não configurado.")

        import gspread
        from google.oauth2.service_account import Credentials

        creds = Credentials.from_service_account_file(
            str(self.service_account_path),
            scopes=self.SCOPES,
        )
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key(self.spreadsheet_id)
        if self.worksheet_name:
            worksheet = spreadsheet.worksheet(self.worksheet_name)
        else:
            worksheet = spreadsheet.sheet1
        return spreadsheet, worksheet

    def test_connection(self) -> str:
        """Testa acesso à planilha e retorna resumo amigável."""
        spreadsheet, worksheet = self._open_worksheet()
        headers = worksheet.row_values(1)
        slots = detect_vaccine_slots(headers)
        return (
            f"Conectado com sucesso!\n"
            f"Planilha: {spreadsheet.title}\n"
            f"Aba: {worksheet.title} ({worksheet.row_count} linhas)\n"
            f"Blocos de vacinas detectados: {len(slots)}"
        )

    def fetch_pending_patients(self) -> list[PatientRow]:
        """Lê a planilha inteira e retorna apenas pacientes evoluídos com vacinas pendentes de nota/envio."""
        _, worksheet = self._open_worksheet()
        all_values = worksheet.get_all_values()
        all_patients = parse_sheet_rows(all_values)
        return [p for p in all_patients if p.has_pending]

    def update_after_send(
        self,
        patients: list[PatientRow],
        nota_marker: str,
        verify_blank_before_write: bool = True,
    ) -> int:
        """
        Grava `Nº da NOTA` (ou 'X') e atualiza 'Autorizada' -> 'Dose enviada'.
        Retorna a quantidade de células atualizadas.
        """
        _, worksheet = self._open_worksheet()
        updates = build_sheet_updates(patients, nota_marker)
        if not updates:
            return 0

        if verify_blank_before_write:
            # Verificação rápida para não sobrescrever caso alguém tenha preenchido manualmente no meio tempo
            nota_ranges = []
            for p in patients:
                if not p.selected:
                    continue
                for v in p.pending_vaccines:
                    nota_ranges.append(f"{col_index_to_letter(v.col_nota)}{p.row_number}")
            if nota_ranges:
                existing = worksheet.batch_get(nota_ranges)
                already_filled = []
                for rng, val in zip(nota_ranges, existing):
                    cell_text = str(val[0][0]).strip() if val and val[0] else ""
                    if cell_text:
                        already_filled.append(f"{rng}='{cell_text}'")
                if already_filled:
                    raise RuntimeError(
                        "Operação cancelada por segurança: as seguintes células de Nº da NOTA "
                        f"já foram preenchidas na planilha: {', '.join(already_filled)}. "
                        "Recarregue a planilha antes de atualizar."
                    )

        worksheet.batch_update(updates, value_input_option="USER_ENTERED")
        return len(updates)
