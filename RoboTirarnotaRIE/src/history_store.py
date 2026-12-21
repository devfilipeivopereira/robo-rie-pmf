"""Histórico local de execuções para auditoria e retomada segura."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class HistoryStore:
    """Persiste execuções em logs/history.json para evitar perda de dados e duplicidade."""

    def __init__(self, app_dir: Path) -> None:
        self.logs_dir = app_dir / "logs"
        self.history_path = self.logs_dir / "history.json"

    def load_all(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def add_record(
        self,
        *,
        cs_name: str,
        cd_pedido: str = "",
        nota_marker: str = "",
        patients_count: int = 0,
        d2_count: int = 0,
        sies_items: list[dict[str, Any]] | None = None,
        pdf_path: str = "",
        printed: bool = False,
        email_sent: bool = False,
        recipients: list[str] | None = None,
        sheet_updated: bool = False,
        status: str = "concluido",
        notes: str = "",
    ) -> dict[str, Any]:
        records = self.load_all()
        entry = {
            "id": datetime.now().strftime("%Y%m%d_%H%M%S_%f"),
            "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            "cs_name": cs_name,
            "cd_pedido": cd_pedido,
            "nota_marker": nota_marker,
            "patients_count": patients_count,
            "d2_count": d2_count,
            "sies_items": sies_items or [],
            "pdf_path": pdf_path,
            "printed": printed,
            "email_sent": email_sent,
            "recipients": recipients or [],
            "sheet_updated": sheet_updated,
            "status": status,
            "notes": notes,
        }
        records.insert(0, entry)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.history_path.write_text(
            json.dumps(records[:500], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return entry
