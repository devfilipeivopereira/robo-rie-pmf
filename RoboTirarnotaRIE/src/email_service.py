"""Geração do e-mail HTML (padrão oficial RIE) e envio via SMTP Gmail / Google Workspace."""

from __future__ import annotations

import html
import smtplib
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any

from .models import BatchPlan

# Cores dos cabeçalhos exatamente no padrão visual usado pela equipe
SLOT_HEADER_COLORS = [
    "#f3f3f3",  # VACINA 1
    "#d9ead3",  # VACINA 2 (verde claro)
    "#cfe2f3",  # VACINA 3 (azul claro)
    "#f4cccc",  # VACINA 4 (rosa claro)
    "#fff2cc",  # VACINA 5 (amarelo claro)
    "#e6d9f2",  # VACINA 6 (lilás claro)
    "#fce5cd",  # VACINA 7 (laranja claro)
]


def get_greeting(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if hour < 12:
        return "Bom dia."
    if hour < 18:
        return "Boa tarde."
    return "Boa noite."


def build_email_html(
    plan: BatchPlan,
    nota_marker: str,
    email_cfg: dict[str, Any],
    now: datetime | None = None,
) -> str:
    """Monta o corpo HTML idêntico ao padrão enviado aos Centros de Saúde."""
    greeting = get_greeting(now)
    marker = (nota_marker or "").strip()
    has_real_note = bool(marker and marker.upper() != "X")

    if has_real_note:
        intro = (
            f"Segue os nomes dos pacientes referente às vacinas especiais "
            f"nota nº: <strong>{html.escape(marker)}</strong>"
        )
    else:
        intro = "Segue os nomes dos pacientes referente às vacinas especiais."

    # 1. Tabela principal (Acompanhamentos da planilha)
    main_table_html = ""
    if plan.patients:
        max_slots = max((len(p.pending_vaccines) for p in plan.patients), default=1)
        max_slots = max(1, max_slots)

        th_style_base = (
            "border:1px solid #000; padding:6px 8px; text-align:center; "
            "font-weight:bold; font-size:12px;"
        )
        td_style_base = (
            "border:1px solid #000; padding:5px 8px; font-size:12px; white-space:nowrap;"
        )

        header_cells = [
            f'<th style="{th_style_base} background-color:#cfe2f3; text-align:left;">Nome do paciente</th>',
            f'<th style="{th_style_base} background-color:#cfe2f3;">Data de<br>nascimento</th>',
            f'<th style="{th_style_base} background-color:#cfe2f3; text-align:left;">CS responsável pela<br>solicitação</th>',
        ]
        for idx in range(max_slots):
            bg = SLOT_HEADER_COLORS[idx % len(SLOT_HEADER_COLORS)]
            header_cells.append(
                f'<th style="{th_style_base} background-color:{bg};">VACINA {idx + 1}</th>'
            )
            header_cells.append(
                f'<th style="{th_style_base} background-color:{bg};">STATUS DA<br>VACINA</th>'
            )

        body_rows: list[str] = []
        for patient in plan.patients:
            pending = patient.pending_vaccines
            row_cells = [
                f'<td style="{td_style_base} text-align:left;">{html.escape(patient.nome)}</td>',
                f'<td style="{td_style_base} text-align:center;">{html.escape(patient.data_nascimento)}</td>',
                f'<td style="{td_style_base} text-align:left;">{html.escape(patient.cs)}</td>',
            ]
            for idx in range(max_slots):
                if idx < len(pending):
                    entry = pending[idx]
                    row_cells.append(
                        f'<td style="{td_style_base} text-align:left;">{html.escape(entry.vacina)}</td>'
                    )
                    if entry.is_negada:
                        status_style = (
                            f"{td_style_base} text-align:left; "
                            "background-color:#f4cccc; color:#990000; font-weight:bold;"
                        )
                    else:
                        status_style = f"{td_style_base} text-align:left;"
                    row_cells.append(
                        f'<td style="{status_style}">{html.escape(entry.status)}</td>'
                    )
                else:
                    row_cells.append(f'<td style="{td_style_base}">&nbsp;</td>')
                    row_cells.append(f'<td style="{td_style_base}">&nbsp;</td>')
            body_rows.append("<tr>" + "".join(row_cells) + "</tr>")

        main_table_html = (
            '<table style="border-collapse:collapse; font-family:Arial, sans-serif; margin-top:16px;">'
            "<thead><tr>"
            + "".join(header_cells)
            + "</tr></thead>"
            + "<tbody>"
            + "".join(body_rows)
            + "</tbody></table>"
        )

    # 2. Tabela secundária D2 (Continuidade de esquema)
    d2_table_html = ""
    if plan.d2_records:
        th_d2 = (
            "border:1px solid #bbb; padding:5px 8px; text-align:left; "
            "font-weight:bold; font-size:12px; background-color:#f3f3f3;"
        )
        td_d2 = "border:1px solid #bbb; padding:5px 8px; font-size:12px; white-space:nowrap;"
        d2_rows = []
        for rec in plan.d2_records:
            d2_rows.append(
                "<tr>"
                f'<td style="{td_d2}">{html.escape(rec.paciente)}</td>'
                f'<td style="{td_d2} text-align:center;">{html.escape(rec.data_nascimento)}</td>'
                f'<td style="{td_d2}">{html.escape(rec.tipo_vacina)}</td>'
                f'<td style="{td_d2} text-align:center;">{html.escape(rec.data_aplicacao)}</td>'
                f'<td style="{td_d2}">{html.escape(rec.dose)}</td>'
                "</tr>"
            )
        d2_table_html = (
            '<div style="margin-top:20px;">'
            '<div style="color:#cc0000; font-weight:bold; text-decoration:underline; '
            'font-family:Arial, sans-serif; font-size:12px; margin-bottom:4px;">D2:</div>'
            '<table style="border-collapse:collapse; font-family:Arial, sans-serif;">'
            "<thead><tr>"
            f'<th style="{th_d2}">Paciente</th>'
            f'<th style="{th_d2}">Data Nascimento</th>'
            f'<th style="{th_d2}">Tipo de Vacina</th>'
            f'<th style="{th_d2}">Data da aplicação</th>'
            f'<th style="{th_d2}">Dose</th>'
            "</tr></thead>"
            "<tbody>"
            + "".join(d2_rows)
            + "</tbody></table></div>"
        )

    footer_note = html.escape(
        str(
            email_cfg.get(
                "footer_note",
                "* FAVOR CONFERIR AS AUTORIZAÇÕES E LIBERAÇÕES DAS VACINAS NOS PRONTUÁRIOS DOS PACIENTES.",
            )
        )
    )
    signature_raw = str(email_cfg.get("signature", "Atenciosamente,\nEquipe de Imunização"))
    signature_html = "<br>".join(html.escape(line) for line in signature_raw.splitlines())

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="utf-8"></head>
<body style="font-family:Arial, sans-serif; font-size:13px; color:#222;">
  <p style="margin:0 0 14px 0;">{html.escape(greeting)}</p>
  <p style="margin:0 0 12px 0;">{intro}</p>
  {main_table_html}
  {d2_table_html}
  <p style="margin:28px 0 14px 0; font-size:12px; font-weight:bold;">{footer_note}</p>
  <p style="margin:0; font-size:12px;">{signature_html}</p>
</body>
</html>
"""


def build_email_plain(
    plan: BatchPlan,
    nota_marker: str,
    email_cfg: dict[str, Any],
    now: datetime | None = None,
) -> str:
    """Versão texto simples de fallback para clientes que não renderizam HTML."""
    lines = [get_greeting(now), ""]
    marker = (nota_marker or "").strip()
    if marker and marker.upper() != "X":
        lines.append(f"Segue os nomes dos pacientes referente às vacinas especiais nota nº: {marker}")
    else:
        lines.append("Segue os nomes dos pacientes referente às vacinas especiais.")
    lines.append("")

    for p in plan.patients:
        vacs = " | ".join(f"{v.vacina}: {v.status}" for v in p.pending_vaccines)
        lines.append(f"- {p.nome} ({p.data_nascimento}) [{p.cs}]: {vacs}")

    if plan.d2_records:
        lines.append("")
        lines.append("D2:")
        for rec in plan.d2_records:
            lines.append(
                f"- {rec.paciente} ({rec.data_nascimento}) | {rec.tipo_vacina} | {rec.data_aplicacao} | {rec.dose}"
            )

    lines.append("")
    lines.append(str(email_cfg.get("footer_note", "")))
    lines.append("")
    lines.append(str(email_cfg.get("signature", "Att")))
    return "\n".join(lines)


class EmailService:
    """Envio via SMTP (Gmail / Google Workspace com Senha de App)."""

    def __init__(self, email_cfg: dict[str, Any]) -> None:
        self.cfg = email_cfg

    def _connect(self):
        host = str(self.cfg.get("smtp_host", "smtp.gmail.com")).strip()
        port = int(self.cfg.get("smtp_port", 587) or 587)
        sender = str(self.cfg.get("sender_email", "")).strip()
        password = str(self.cfg.get("app_password", "")).strip()

        if not sender:
            raise ValueError("E-mail remetente não configurado na aba Configurações.")
        if not password:
            raise ValueError(
                "Senha de App do Gmail não configurada na aba Configurações.\n"
                "Gere uma Senha de App em Conta Google -> Segurança -> Verificação em 2 etapas -> Senhas de app."
            )

        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
            server.ehlo()
            server.starttls()
            server.ehlo()
        server.login(sender, password)
        return server

    def test_connection(self) -> str:
        with self._connect():
            sender = self.cfg.get("sender_email", "")
            host = self.cfg.get("smtp_host", "smtp.gmail.com")
            return f"Autenticação SMTP bem-sucedida!\nServidor: {host}\nConta: {sender}"

    def save_preview(self, html_body: str, preview_path: Path) -> Path:
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        preview_path.write_text(html_body, encoding="utf-8")
        return preview_path

    def send_batch_email(
        self,
        plan: BatchPlan,
        nota_marker: str,
        recipients: list[str] | None = None,
        subject_override: str | None = None,
    ) -> list[str]:
        to_list = [e.strip() for e in (recipients or plan.recipients) if e.strip()]
        if not to_list:
            raise ValueError(f"Nenhum e-mail destinatário informado para o CS '{plan.cs_name}'.")

        cc_raw = str(self.cfg.get("cc_emails", "")).replace(";", ",")
        cc_list = [e.strip() for e in cc_raw.split(",") if e.strip()]

        sender_email = str(self.cfg.get("sender_email", "")).strip()
        sender_name = str(self.cfg.get("sender_name", "Imunização")).strip()
        subject = (
            subject_override.strip()
            if subject_override and subject_override.strip()
            else str(self.cfg.get("subject_template", "nomes pctes imunos especiais")).strip()
        )

        msg = EmailMessage()
        msg["From"] = formataddr((sender_name, sender_email))
        msg["To"] = ", ".join(to_list)
        if cc_list:
            msg["Cc"] = ", ".join(cc_list)
        msg["Subject"] = subject

        now = datetime.now()
        plain_body = build_email_plain(plan, nota_marker, self.cfg, now=now)
        html_body = build_email_html(plan, nota_marker, self.cfg, now=now)

        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype="html")

        with self._connect() as server:
            server.send_message(msg)

        return to_list + cc_list
