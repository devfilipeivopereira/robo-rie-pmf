"""Interface Desktop Windows (CustomTkinter) do RoboTirarnotaRIE."""

from __future__ import annotations

import os
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk

from .batch_planner import build_batch_plan, group_pending_by_cs
from .config_manager import ConfigManager, normalize_text
from .d2_loader import load_d2_file
from .email_service import EmailService, build_email_html
from .history_store import HistoryStore
from .models import BatchPlan, CSMapping, D2Record, PatientRow, VaccineMapping
from .sheets_service import GoogleSheetsService
from .sies_bot import SiesBot, print_pdf_windows

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")


class RoboApp(ctk.CTk):
    """Aplicativo desktop separado para emissão de notas SIES, envio de e-mail e atualização da planilha RIE."""

    def __init__(self) -> None:
        super().__init__()
        self.title("RoboTirarnotaRIE — Imunobiológicos Especiais (SMS Florianópolis)")
        self.geometry("1340x860")
        self.minsize(1120, 720)

        self.config_mgr = ConfigManager()
        self.history = HistoryStore(self.config_mgr.app_dir)

        # Estado em memória da sessão
        self.all_pending_patients: list[PatientRow] = []
        self.all_d2_records: list[D2Record] = []
        self.d2_unassigned: list[D2Record] = []
        self.d2_file_label_text: str = "Nenhum arquivo D2 carregado"
        self.grouped_by_cs: dict[str, dict[str, list]] = {}
        self.selected_cs: str | None = None
        self.current_plan: BatchPlan | None = None
        self.is_busy: bool = False

        # Referências de widgets dinâmicos
        self.vaccine_row_widgets: list[dict[str, Any]] = []
        self.cs_row_widgets: list[dict[str, Any]] = []
        self.patient_check_vars: list[tuple[PatientRow, ctk.BooleanVar]] = []
        self.d2_check_vars: list[tuple[D2Record, ctk.BooleanVar]] = []

        self._build_layout()
        self._load_settings_into_ui()
        self._render_vaccines_tab()
        self._render_cs_tab()
        self._render_history_tab()
        self.log("Aplicativo pronto. Clique em 'Carregar Planilha Google' para começar.")

    # ------------------------------------------------------------------
    # Utilitários thread-safe de UI
    # ------------------------------------------------------------------
    def log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}\n"

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, _append)

    def _ask_yes_no_threadsafe(self, title: str, msg: str) -> bool:
        """Exibe messagebox.askyesno na thread principal e devolve a resposta para a worker thread."""
        if threading.current_thread() is threading.main_thread():
            return bool(messagebox.askyesno(title, msg))
        evt = threading.Event()
        holder = {"ans": False}

        def _prompt():
            holder["ans"] = bool(messagebox.askyesno(title, msg))
            evt.set()

        self.after(0, _prompt)
        evt.wait()
        return holder["ans"]

    def _show_info(self, title: str, msg: str) -> None:
        self.after(0, lambda: messagebox.showinfo(title, msg))

    def _show_error(self, title: str, msg: str) -> None:
        self.after(0, lambda: messagebox.showerror(title, msg))

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self.is_busy = busy

        def _apply():
            state = "disabled" if busy else "normal"
            for btn in (
                self.btn_load_sheet,
                self.btn_load_d2,
                self.btn_run_all,
                self.btn_only_sies,
                self.btn_only_email,
                self.btn_only_sheet,
            ):
                btn.configure(state=state)
            if status_text:
                self.status_label.configure(text=status_text)

        self.after(0, _apply)

    def _run_in_thread(self, target, status_text: str) -> None:
        if self.is_busy:
            messagebox.showwarning("Aguarde", "Já existe uma operação em andamento.")
            return
        self._set_busy(True, status_text)

        def _wrapper():
            try:
                target()
            except Exception as exc:
                self.log(f"ERRO: {exc}")
                self._show_error("Erro na operação", str(exc))
            finally:
                self._set_busy(False, "Pronto")

        threading.Thread(target=_wrapper, daemon=True).start()

    # ------------------------------------------------------------------
    # Construção do layout principal (5 Abas)
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.grid(row=0, column=0, sticky="nsew", padx=10, pady=(8, 6))

        self.tab_op = self.tabs.add("Operação")
        self.tab_vac = self.tabs.add("Vacinas (De/Para)")
        self.tab_cs = self.tabs.add("Unidades / CSs e E-mails")
        self.tab_hist = self.tabs.add("Histórico")
        self.tab_cfg = self.tabs.add("Configurações & Testes")

        self._build_operation_tab()
        self._build_vaccines_tab()
        self._build_cs_tab()
        self._build_history_tab()
        self._build_settings_tab()

    # ------------------------------------------------------------------
    # ABA 1: OPERAÇÃO
    # ------------------------------------------------------------------
    def _build_operation_tab(self) -> None:
        self.tab_op.grid_rowconfigure(1, weight=1)
        self.tab_op.grid_rowconfigure(2, weight=0)
        self.tab_op.grid_columnconfigure(0, weight=0, minsize=290)
        self.tab_op.grid_columnconfigure(1, weight=1)

        # Barra superior
        top_bar = ctk.CTkFrame(self.tab_op)
        top_bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(4, 8))

        self.btn_load_sheet = ctk.CTkButton(
            top_bar,
            text="🔄 Carregar Planilha Google",
            width=210,
            command=self._on_load_sheet,
        )
        self.btn_load_sheet.pack(side="left", padx=6, pady=6)

        self.btn_load_d2 = ctk.CTkButton(
            top_bar,
            text="📂 Importar D2 (.xlsx / .csv)",
            width=200,
            fg_color="#3b6e8c",
            command=self._on_load_d2,
        )
        self.btn_load_d2.pack(side="left", padx=6, pady=6)

        self.btn_clear_d2 = ctk.CTkButton(
            top_bar,
            text="Limpar D2",
            width=85,
            fg_color="gray40",
            command=self._on_clear_d2,
        )
        self.btn_clear_d2.pack(side="left", padx=(0, 8), pady=6)

        self.d2_status_lbl = ctk.CTkLabel(top_bar, text=self.d2_file_label_text, text_color="gray")
        self.d2_status_lbl.pack(side="left", padx=6)

        self.status_label = ctk.CTkLabel(top_bar, text="Pronto", font=ctk.CTkFont(weight="bold"))
        self.status_label.pack(side="right", padx=12)

        # Painel esquerdo: Lista de CSs
        left_frame = ctk.CTkFrame(self.tab_op)
        left_frame.grid(row=1, column=0, sticky="nsew", padx=(6, 4), pady=4)
        left_frame.grid_rowconfigure(2, weight=1)
        left_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left_frame,
            text="CSs com Pendências",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self.cs_filter_var = ctk.StringVar()
        self.cs_filter_var.trace_add("write", lambda *_: self._refresh_cs_sidebar())
        ctk.CTkEntry(
            left_frame,
            placeholder_text="Filtrar CS...",
            textvariable=self.cs_filter_var,
        ).grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))

        self.cs_sidebar = ctk.CTkScrollableFrame(left_frame)
        self.cs_sidebar.grid(row=2, column=0, sticky="nsew", padx=6, pady=(0, 6))

        # Painel direito: Detalhes do lote do CS selecionado
        right_frame = ctk.CTkScrollableFrame(self.tab_op)
        right_frame.grid(row=1, column=1, sticky="nsew", padx=(4, 6), pady=4)
        right_frame.grid_columnconfigure(0, weight=1)
        self.right_panel = right_frame

        # Cabeçalho do CS selecionado
        header_box = ctk.CTkFrame(right_frame)
        header_box.grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 6))
        header_box.grid_columnconfigure(1, weight=1)

        self.lbl_selected_cs = ctk.CTkLabel(
            header_box,
            text="Selecione um CS à esquerda",
            font=ctk.CTkFont(size=18, weight="bold"),
        )
        self.lbl_selected_cs.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 2))

        self.lbl_sies_entity = ctk.CTkLabel(header_box, text="SIES: —", text_color="gray")
        self.lbl_sies_entity.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 6))

        ctk.CTkLabel(header_box, text="Para (E-mails do CS):").grid(
            row=2, column=0, sticky="w", padx=10, pady=4
        )
        self.entry_recipients = ctk.CTkEntry(
            header_box, placeholder_text="email1@floripa.sc.gov.br, email2@..."
        )
        self.entry_recipients.grid(row=2, column=1, sticky="ew", padx=(4, 10), pady=4)

        ctk.CTkLabel(header_box, text="Obs. Nota SIES:").grid(
            row=3, column=0, sticky="w", padx=10, pady=4
        )
        self.entry_obs_nfm = ctk.CTkEntry(header_box)
        self.entry_obs_nfm.grid(row=3, column=1, sticky="ew", padx=(4, 10), pady=4)

        ctk.CTkLabel(header_box, text="Nº Nota manual (opcional):").grid(
            row=4, column=0, sticky="w", padx=10, pady=(4, 8)
        )
        self.entry_manual_nota = ctk.CTkEntry(
            header_box,
            placeholder_text="Deixe vazio no fluxo automático (ou informe nº / X para só enviar e-mail ou atualizar planilha)",
        )
        self.entry_manual_nota.grid(row=4, column=1, sticky="ew", padx=(4, 10), pady=(4, 8))

        # Alertas / Validações
        self.warnings_box = ctk.CTkTextbox(right_frame, height=62, fg_color="#3b2615", text_color="#ffd699")
        self.warnings_box.grid(row=1, column=0, sticky="ew", padx=6, pady=(0, 6))
        self.warnings_box.grid_remove()

        # Resumo de Doses SIES
        self.sies_summary_frame = ctk.CTkFrame(right_frame)
        self.sies_summary_frame.grid(row=2, column=0, sticky="ew", padx=6, pady=4)
        ctk.CTkLabel(
            self.sies_summary_frame,
            text="Resumo de Doses para Nota no SIES (Planilha + D2)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(6, 4))
        self.sies_summary_content = ctk.CTkFrame(self.sies_summary_frame, fg_color="transparent")
        self.sies_summary_content.pack(fill="x", padx=10, pady=(0, 8))

        # Tabela 1: Pacientes da Planilha
        self.patients_frame = ctk.CTkFrame(right_frame)
        self.patients_frame.grid(row=3, column=0, sticky="ew", padx=6, pady=4)
        ctk.CTkLabel(
            self.patients_frame,
            text="Tabela 1 — Acompanhamentos da Planilha Google",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(6, 4))
        self.patients_list_container = ctk.CTkFrame(self.patients_frame, fg_color="transparent")
        self.patients_list_container.pack(fill="x", padx=10, pady=(0, 8))

        # Tabela 2: D2
        self.d2_frame = ctk.CTkFrame(right_frame)
        self.d2_frame.grid(row=4, column=0, sticky="ew", padx=6, pady=4)
        d2_hdr = ctk.CTkFrame(self.d2_frame, fg_color="transparent")
        d2_hdr.pack(fill="x", padx=10, pady=(6, 4))
        ctk.CTkLabel(
            d2_hdr,
            text="Tabela 2 — D2 (Continuidade de Esquema)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")
        self.btn_attach_d2 = ctk.CTkButton(
            d2_hdr,
            text="+ Vincular D2 sem coluna CS a este CS",
            width=240,
            height=26,
            fg_color="#8a5a19",
            command=self._on_attach_unassigned_d2,
        )
        self.btn_attach_d2.pack(side="right")
        self.btn_attach_d2.pack_forget()
        self.d2_list_container = ctk.CTkFrame(self.d2_frame, fg_color="transparent")
        self.d2_list_container.pack(fill="x", padx=10, pady=(0, 8))

        # Opções + Botões de Execução
        actions_frame = ctk.CTkFrame(right_frame)
        actions_frame.grid(row=5, column=0, sticky="ew", padx=6, pady=(6, 4))

        opts_row = ctk.CTkFrame(actions_frame, fg_color="transparent")
        opts_row.pack(fill="x", padx=10, pady=(8, 4))
        self.var_assisted = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opts_row,
            text="Modo assistido (pausar antes do OK final da NFM no SIES)",
            variable=self.var_assisted,
        ).pack(side="left", padx=(0, 16))
        self.var_auto_print = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opts_row,
            text="Imprimir boleto automaticamente após emitir nota",
            variable=self.var_auto_print,
        ).pack(side="left")

        main_btns = ctk.CTkFrame(actions_frame, fg_color="transparent")
        main_btns.pack(fill="x", padx=10, pady=(4, 6))

        self.btn_preview_email = ctk.CTkButton(
            main_btns,
            text="👁️ Pré-visualizar E-mail",
            width=180,
            fg_color="#4a5568",
            command=self._on_preview_email,
        )
        self.btn_preview_email.pack(side="left", padx=(0, 8))

        self.btn_run_all = ctk.CTkButton(
            main_btns,
            text="🚀 Executar Fluxo Completo (SIES → E-mail → Planilha)",
            height=38,
            fg_color="#1f7a4c",
            hover_color="#165c38",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_run_full_flow,
        )
        self.btn_run_all.pack(side="left", fill="x", expand=True)

        step_btns = ctk.CTkFrame(actions_frame, fg_color="transparent")
        step_btns.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkLabel(step_btns, text="Etapas individuais (retomada segura):", text_color="gray").pack(
            side="left", padx=(0, 8)
        )
        self.btn_only_sies = ctk.CTkButton(
            step_btns, text="1. Só Nota SIES", width=130, fg_color="#355c7d", command=self._on_only_sies
        )
        self.btn_only_sies.pack(side="left", padx=4)
        self.btn_only_email = ctk.CTkButton(
            step_btns, text="2. Só E-mail", width=120, fg_color="#355c7d", command=self._on_only_email
        )
        self.btn_only_email.pack(side="left", padx=4)
        self.btn_only_sheet = ctk.CTkButton(
            step_btns, text="3. Só Planilha", width=125, fg_color="#355c7d", command=self._on_only_sheet
        )
        self.btn_only_sheet.pack(side="left", padx=4)

        # Console de Logs (rodapé da aba Operação)
        log_frame = ctk.CTkFrame(self.tab_op)
        log_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(4, 4))
        log_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(log_frame, text="Log de Execução", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(4, 0)
        )
        self.log_box = ctk.CTkTextbox(log_frame, height=120, state="disabled", font=ctk.CTkFont(family="Consolas", size=11))
        self.log_box.grid(row=1, column=0, sticky="ew", padx=6, pady=(2, 6))

    # ------------------------------------------------------------------
    # Handlers da Aba 1: Operação
    # ------------------------------------------------------------------
    def _on_load_sheet(self) -> None:
        def _worker():
            gs = self.config_mgr.data["google_sheets"]
            svc = GoogleSheetsService(
                service_account_path=self.config_mgr.resolve_path(gs["service_account_path"]),
                spreadsheet_id=gs["spreadsheet_id"],
                worksheet_name=gs.get("worksheet_name", ""),
            )
            self.log("Conectando ao Google Sheets e lendo linhas pendentes...")
            pending = svc.fetch_pending_patients()
            self.all_pending_patients = pending
            self.log(f"Planilha carregada: {len(pending)} paciente(s) evoluído(s) com vacinas pendentes.")
            self.after(0, self._rebuild_groups_and_refresh)

        self._run_in_thread(_worker, "Carregando Google Sheets...")

    def _on_load_d2(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Selecionar relatório de D2 (Celk Saúde / Doses Aplicadas)",
            filetypes=[("Planilhas Excel / CSV", "*.xlsx *.xlsm *.csv *.txt"), ("Todos os arquivos", "*.*")],
        )
        if not path_str:
            return
        try:
            records, has_cs, headers = load_d2_file(Path(path_str))
        except Exception as exc:
            messagebox.showerror("Erro ao ler arquivo D2", str(exc))
            return

        if has_cs:
            self.all_d2_records = records
            self.d2_unassigned = [r for r in records if not r.cs.strip()]
        else:
            self.all_d2_records = []
            self.d2_unassigned = records

        fname = Path(path_str).name
        msg = f"D2: {fname} ({len(records)} registro(s)"
        if not has_cs:
            msg += " — sem coluna CS; vincule no painel do CS)"
        else:
            msg += ")"
        self.d2_file_label_text = msg
        self.d2_status_lbl.configure(text=msg, text_color="#4da6ff")
        self.log(f"Relatório D2 importado: {fname} ({len(records)} linhas; coluna CS={has_cs}).")
        self._rebuild_groups_and_refresh()

    def _on_clear_d2(self) -> None:
        self.all_d2_records = []
        self.d2_unassigned = []
        self.d2_file_label_text = "Nenhum arquivo D2 carregado"
        self.d2_status_lbl.configure(text=self.d2_file_label_text, text_color="gray")
        self._rebuild_groups_and_refresh()

    def _on_attach_unassigned_d2(self) -> None:
        if not self.selected_cs or not self.d2_unassigned:
            return
        for rec in self.d2_unassigned:
            rec.cs = self.selected_cs
            self.all_d2_records.append(rec)
        count = len(self.d2_unassigned)
        self.d2_unassigned = []
        self.log(f"{count} registro(s) de D2 vinculados ao CS '{self.selected_cs}'.")
        self._rebuild_groups_and_refresh()

    def _rebuild_groups_and_refresh(self) -> None:
        self.grouped_by_cs = group_pending_by_cs(
            self.all_pending_patients, self.all_d2_records, self.config_mgr
        )
        self._refresh_cs_sidebar()
        if self.selected_cs and self.selected_cs in self.grouped_by_cs:
            self._select_cs(self.selected_cs)
        elif self.grouped_by_cs:
            first_cs = next(iter(self.grouped_by_cs.keys()))
            self._select_cs(first_cs)
        else:
            self.selected_cs = None
            self.current_plan = None

    def _refresh_cs_sidebar(self) -> None:
        for child in self.cs_sidebar.winfo_children():
            child.destroy()

        filtro = normalize_text(self.cs_filter_var.get())
        if not self.grouped_by_cs:
            ctk.CTkLabel(
                self.cs_sidebar,
                text="Nenhuma pendência carregada.\nClique em 'Carregar Planilha Google'.",
                text_color="gray",
                justify="center",
            ).pack(pady=24)
            return

        for cs_name, bucket in self.grouped_by_cs.items():
            if filtro and filtro not in normalize_text(cs_name):
                continue
            plan_preview = build_batch_plan(cs_name, bucket["patients"], bucket["d2"], self.config_mgr)
            badge = f"SIES: {plan_preview.total_doses_sies}d" if plan_preview.requires_sies_note else "Sem nota (X)"
            label = f"{cs_name}\n{len(bucket['patients'])} plan · {len(bucket['d2'])} D2  |  {badge}"
            is_sel = cs_name == self.selected_cs
            btn = ctk.CTkButton(
                self.cs_sidebar,
                text=label,
                anchor="w",
                height=48,
                fg_color="#1f538d" if is_sel else "gray25",
                hover_color="#2a6cb5",
                command=lambda c=cs_name: self._select_cs(c),
            )
            btn.pack(fill="x", padx=2, pady=3)

    def _select_cs(self, cs_name: str) -> None:
        self.selected_cs = cs_name
        self._refresh_cs_sidebar()
        bucket = self.grouped_by_cs.get(cs_name, {"patients": [], "d2": []})
        cs_map = self.config_mgr.find_cs_mapping(cs_name)

        self.entry_recipients.delete(0, "end")
        if cs_map and cs_map.emails:
            self.entry_recipients.insert(0, cs_map.emails)

        self.entry_obs_nfm.delete(0, "end")
        self.entry_obs_nfm.insert(
            0, str(self.config_mgr.data["sies"].get("default_obs_nfm", "Nomes dos pacientes enviados por e-mail."))
        )
        self.entry_manual_nota.delete(0, "end")

        self._render_cs_details(cs_name, bucket["patients"], bucket["d2"])

    def _render_cs_details(
        self, cs_name: str, patients: list[PatientRow], d2_records: list[D2Record]
    ) -> None:
        rec_raw = self.entry_recipients.get().replace(";", ",")
        recipients = [e.strip() for e in rec_raw.split(",") if e.strip()]
        plan = build_batch_plan(cs_name, patients, d2_records, self.config_mgr, override_recipients=recipients)
        self.current_plan = plan

        self.lbl_selected_cs.configure(text=f"CS: {cs_name}")
        if plan.sies_codigo:
            self.lbl_sies_entity.configure(
                text=f"SIES: {plan.sies_nome} (cód. {plan.sies_codigo})", text_color="#66b3ff"
            )
        else:
            self.lbl_sies_entity.configure(
                text="SIES: Unidade não vinculada (configure na aba Unidades / CSs)", text_color="#ff8080"
            )

        # Avisos
        if plan.warnings:
            self.warnings_box.grid()
            self.warnings_box.configure(state="normal")
            self.warnings_box.delete("1.0", "end")
            self.warnings_box.insert("1.0", "\n".join(f"⚠ {w}" for w in plan.warnings))
            self.warnings_box.configure(state="disabled")
        else:
            self.warnings_box.grid_remove()

        # Resumo SIES
        for w in self.sies_summary_content.winfo_children():
            w.destroy()

        if plan.requires_sies_note:
            for item in plan.sies_items:
                row_txt = (
                    f"• {item.nome_exibicao}: {item.qtd_total} dose(s)  "
                    f"[Planilha: {item.qtd_planilha} + D2: {item.qtd_d2}]  →  "
                    f"{item.sies_insumo} ({item.sies_unidade})"
                )
                ctk.CTkLabel(
                    self.sies_summary_content,
                    text=row_txt,
                    anchor="w",
                    font=ctk.CTkFont(weight="bold"),
                ).pack(fill="x", pady=2)
            self.btn_run_all.configure(
                text=f"🚀 Executar Fluxo Completo (Emitir Nota SIES [{plan.total_doses_sies}d] → E-mail → Planilha)"
            )
        else:
            ctk.CTkLabel(
                self.sies_summary_content,
                text="✓ Nenhuma vacina deste CS exige nota no SIES — o robô vai pular o SIES, enviar e-mail sem número de nota e preencher 'X' na planilha.",
                text_color="#66d98c",
                anchor="w",
                wraplength=850,
            ).pack(fill="x", pady=2)
            self.btn_run_all.configure(
                text="📧 Executar Fluxo Sem Nota (Enviar E-mail → Marcar 'X' na Planilha)"
            )

        # Tabela 1: Pacientes
        for w in self.patients_list_container.winfo_children():
            w.destroy()
        self.patient_check_vars.clear()

        if not patients:
            ctk.CTkLabel(
                self.patients_list_container, text="Nenhum paciente pendente da planilha neste CS.", text_color="gray"
            ).pack(anchor="w", pady=4)
        else:
            for p in patients:
                var = ctk.BooleanVar(value=p.selected)
                self.patient_check_vars.append((p, var))
                vacs_str = "  |  ".join(f"{v.vacina} ({v.status})" for v in p.pending_vaccines)
                text = f"L{p.row_number} · {p.nome} ({p.data_nascimento})  —  {vacs_str}"
                cb = ctk.CTkCheckBox(
                    self.patients_list_container,
                    text=text,
                    variable=var,
                    command=lambda pat=p, v=var: self._on_toggle_patient(pat, v),
                )
                cb.pack(anchor="w", pady=2)

        # Tabela 2: D2
        for w in self.d2_list_container.winfo_children():
            w.destroy()
        self.d2_check_vars.clear()

        if self.d2_unassigned:
            self.btn_attach_d2.configure(
                text=f"+ Vincular {len(self.d2_unassigned)} D2 sem coluna CS a este CS"
            )
            self.btn_attach_d2.pack(side="right")
        else:
            self.btn_attach_d2.pack_forget()

        if not d2_records:
            ctk.CTkLabel(
                self.d2_list_container, text="Nenhum registro de D2 para este CS.", text_color="gray"
            ).pack(anchor="w", pady=4)
        else:
            for rec in d2_records:
                var = ctk.BooleanVar(value=rec.selected)
                self.d2_check_vars.append((rec, var))
                text = (
                    f"{rec.paciente} ({rec.data_nascimento})  |  {rec.tipo_vacina}  |  "
                    f"Aplicação: {rec.data_aplicacao} ({rec.dose})"
                )
                cb = ctk.CTkCheckBox(
                    self.d2_list_container,
                    text=text,
                    variable=var,
                    command=lambda r=rec, v=var: self._on_toggle_d2(r, v),
                )
                cb.pack(anchor="w", pady=2)

    def _on_toggle_patient(self, patient: PatientRow, var: ctk.BooleanVar) -> None:
        patient.selected = bool(var.get())
        if self.selected_cs:
            bucket = self.grouped_by_cs[self.selected_cs]
            self._render_cs_details(self.selected_cs, bucket["patients"], bucket["d2"])

    def _on_toggle_d2(self, rec: D2Record, var: ctk.BooleanVar) -> None:
        rec.selected = bool(var.get())
        if self.selected_cs:
            bucket = self.grouped_by_cs[self.selected_cs]
            self._render_cs_details(self.selected_cs, bucket["patients"], bucket["d2"])

    def _build_live_plan(self) -> BatchPlan:
        if not self.selected_cs:
            raise ValueError("Selecione um CS na lista à esquerda primeiro.")
        bucket = self.grouped_by_cs.get(self.selected_cs, {"patients": [], "d2": []})
        rec_raw = self.entry_recipients.get().replace(";", ",")
        recipients = [e.strip() for e in rec_raw.split(",") if e.strip()]
        return build_batch_plan(
            self.selected_cs, bucket["patients"], bucket["d2"], self.config_mgr, override_recipients=recipients
        )

    def _on_preview_email(self) -> None:
        try:
            plan = self._build_live_plan()
        except Exception as exc:
            messagebox.showwarning("Atenção", str(exc))
            return
        nota_preview = self.entry_manual_nota.get().strip() or (
            "EXEMPLO-SIES" if plan.requires_sies_note else "X"
        )
        html_body = build_email_html(plan, nota_preview, self.config_mgr.data["email"])
        preview_path = self.config_mgr.app_dir / "previews" / "preview_email.html"
        EmailService(self.config_mgr.data["email"]).save_preview(html_body, preview_path)
        webbrowser.open(preview_path.as_uri())
        self.log(f"Prévia do e-mail aberta no navegador: {preview_path}")

    def _validate_before_run(self, plan: BatchPlan, need_sies: bool, need_email: bool) -> bool:
        if not plan.patients and not plan.d2_records:
            messagebox.showwarning("Lote vazio", "Selecione ao menos 1 paciente da planilha ou registro D2.")
            return False
        if plan.unmapped_vaccines:
            ans = messagebox.askyesno(
                "Vacinas sem De/Para",
                "As seguintes vacinas não estão cadastradas na aba 'Vacinas (De/Para)':\n"
                + ", ".join(plan.unmapped_vaccines)
                + "\n\nRecomenda-se cadastrar antes para não faltar dose na nota.\nDeseja continuar mesmo assim?",
            )
            if not ans:
                return False
        if need_sies and plan.requires_sies_note and not plan.sies_codigo:
            messagebox.showerror(
                "Código SIES ausente",
                f"O CS '{plan.cs_name}' não possui código SIES vinculado. Configure na aba 'Unidades / CSs'.",
            )
            return False
        if need_email and not plan.recipients:
            messagebox.showerror(
                "E-mail ausente",
                f"Informe ao menos um e-mail destinatário para o CS '{plan.cs_name}' antes de enviar.",
            )
            return False
        return True

    def _on_run_full_flow(self) -> None:
        try:
            plan = self._build_live_plan()
        except Exception as exc:
            messagebox.showwarning("Atenção", str(exc))
            return

        if not self._validate_before_run(plan, need_sies=True, need_email=True):
            return

        obs_nfm = self.entry_obs_nfm.get().strip()
        assisted = bool(self.var_assisted.get())
        auto_print = bool(self.var_auto_print.get())

        summary_msg = (
            f"CS: {plan.cs_name}\n"
            f"Pacientes da planilha: {len(plan.patients)} | D2: {len(plan.d2_records)}\n"
            f"Destinatário(s): {', '.join(plan.recipients)}\n"
        )
        if plan.requires_sies_note:
            items_txt = "\n".join(f"  - {i.nome_exibicao}: {i.qtd_total} dose(s)" for i in plan.sies_items)
            summary_msg += f"\nNota SIES a emitir:\n{items_txt}\nObs. NFM: {obs_nfm}"
        else:
            summary_msg += "\nNenhuma vacina de SIES: será enviado e-mail sem nota e marcado 'X' na planilha."

        if not messagebox.askyesno("Confirmar Execução Completa", summary_msg + "\n\nDeseja iniciar?"):
            return

        def _worker():
            cd_pedido = ""
            nota_marker = "X"
            pdf_path = ""
            printed = False
            email_sent = False
            sheet_updated = False

            try:
                # 1. SIES (se necessário)
                if plan.requires_sies_note:
                    sies_cfg = self.config_mgr.data["sies"]
                    bot = SiesBot(
                        sies_cfg=sies_cfg,
                        pdf_dir=self.config_mgr.resolve_path(sies_cfg.get("pdf_dir", "notas_pdf")),
                        log_fn=self.log,
                        confirm_fn=self._ask_yes_no_threadsafe,
                    )

                    def _on_ped(ped: str, _dt: str):
                        nonlocal cd_pedido
                        cd_pedido = ped

                    res = bot.emit_note_for_batch(
                        plan=plan,
                        obs_nfm=obs_nfm,
                        assisted_mode=assisted,
                        auto_print=auto_print,
                        on_pedido_created=_on_ped,
                    )
                    cd_pedido = res.cd_pedido
                    nota_marker = res.cd_nfm
                    pdf_path = res.pdf_path or ""
                    printed = res.printed
                    # Preenche o campo de nota manual na tela caso precise retomar depois
                    self.after(0, lambda m=nota_marker: self._set_manual_nota(m))
                else:
                    self.log("Lote sem vacinas de SIES — pulando etapa SIES (marcador = 'X').")

                # 2. E-mail
                self.log(f"Enviando e-mail para {', '.join(plan.recipients)} (marcador: {nota_marker})...")
                email_svc = EmailService(self.config_mgr.data["email"])
                email_svc.send_batch_email(plan, nota_marker)
                email_sent = True
                self.log("  ✓ E-mail enviado com sucesso!")

                # 3. Planilha Google
                if plan.patients:
                    self.log(f"Atualizando planilha Google (Nº da NOTA = '{nota_marker}', Autorizada → Dose enviada)...")
                    gs = self.config_mgr.data["google_sheets"]
                    sheets_svc = GoogleSheetsService(
                        service_account_path=self.config_mgr.resolve_path(gs["service_account_path"]),
                        spreadsheet_id=gs["spreadsheet_id"],
                        worksheet_name=gs.get("worksheet_name", ""),
                    )
                    updated_cells = sheets_svc.update_after_send(plan.patients, nota_marker)
                    sheet_updated = True
                    self.log(f"  ✓ Planilha atualizada ({updated_cells} célula(s) gravadas)!")
                else:
                    sheet_updated = True
                    self.log("Lote apenas de D2 — nenhuma célula da planilha Google precisou ser alterada.")

                self.history.add_record(
                    cs_name=plan.cs_name,
                    cd_pedido=cd_pedido,
                    nota_marker=nota_marker,
                    patients_count=len(plan.patients),
                    d2_count=len(plan.d2_records),
                    sies_items=[
                        {"vacina": i.nome_exibicao, "insumo": i.sies_insumo, "doses": i.qtd_total}
                        for i in plan.sies_items
                    ],
                    pdf_path=pdf_path,
                    printed=printed,
                    email_sent=email_sent,
                    recipients=plan.recipients,
                    sheet_updated=sheet_updated,
                    status="concluido",
                )
                self.after(0, self._render_history_tab)
                self._show_info(
                    "Concluído!",
                    f"Processo finalizado para {plan.cs_name}!\n"
                    f"Marcador / Nota: {nota_marker}\n"
                    f"E-mail enviado: Sim\n"
                    f"Planilha atualizada: Sim",
                )
            except Exception as exc:
                self.history.add_record(
                    cs_name=plan.cs_name,
                    cd_pedido=cd_pedido,
                    nota_marker=nota_marker if nota_marker != "X" or not plan.requires_sies_note else "",
                    patients_count=len(plan.patients),
                    d2_count=len(plan.d2_records),
                    pdf_path=pdf_path,
                    printed=printed,
                    email_sent=email_sent,
                    recipients=plan.recipients,
                    sheet_updated=sheet_updated,
                    status="parcial/erro",
                    notes=str(exc),
                )
                self.after(0, self._render_history_tab)
                raise

        self._run_in_thread(_worker, f"Executando fluxo para {plan.cs_name}...")

    def _set_manual_nota(self, val: str) -> None:
        self.entry_manual_nota.delete(0, "end")
        self.entry_manual_nota.insert(0, val)

    def _on_only_sies(self) -> None:
        try:
            plan = self._build_live_plan()
        except Exception as exc:
            messagebox.showwarning("Atenção", str(exc))
            return
        if not plan.requires_sies_note:
            messagebox.showinfo("Sem nota SIES", "Nenhuma vacina deste CS exige nota no SIES (use marcador 'X').")
            return
        if not self._validate_before_run(plan, need_sies=True, need_email=False):
            return

        obs_nfm = self.entry_obs_nfm.get().strip()
        assisted = bool(self.var_assisted.get())
        auto_print = bool(self.var_auto_print.get())

        def _worker():
            sies_cfg = self.config_mgr.data["sies"]
            bot = SiesBot(
                sies_cfg=sies_cfg,
                pdf_dir=self.config_mgr.resolve_path(sies_cfg.get("pdf_dir", "notas_pdf")),
                log_fn=self.log,
                confirm_fn=self._ask_yes_no_threadsafe,
            )
            res = bot.emit_note_for_batch(plan, obs_nfm=obs_nfm, assisted_mode=assisted, auto_print=auto_print)
            self.after(0, lambda: self._set_manual_nota(res.cd_nfm))
            self.history.add_record(
                cs_name=plan.cs_name,
                cd_pedido=res.cd_pedido,
                nota_marker=res.cd_nfm,
                patients_count=len(plan.patients),
                d2_count=len(plan.d2_records),
                pdf_path=res.pdf_path or "",
                printed=res.printed,
                email_sent=False,
                sheet_updated=False,
                status="somente_sies",
            )
            self.after(0, self._render_history_tab)
            self._show_info(
                "Nota Emitida",
                f"NFM nº {res.cd_nfm} emitida com sucesso!\n"
                "O número já foi preenchido no campo 'Nº Nota manual' para você enviar o e-mail e atualizar a planilha.",
            )

        self._run_in_thread(_worker, f"Emitindo nota SIES para {plan.cs_name}...")

    def _on_only_email(self) -> None:
        try:
            plan = self._build_live_plan()
        except Exception as exc:
            messagebox.showwarning("Atenção", str(exc))
            return
        if not self._validate_before_run(plan, need_sies=False, need_email=True):
            return
        nota_marker = self.entry_manual_nota.get().strip() or ("X" if not plan.requires_sies_note else "")
        if plan.requires_sies_note and not nota_marker:
            if not messagebox.askyesno(
                "Sem número de nota",
                "O campo 'Nº Nota manual' está vazio. Deseja enviar o e-mail mesmo assim sem número de nota?",
            ):
                return

        def _worker():
            EmailService(self.config_mgr.data["email"]).send_batch_email(plan, nota_marker)
            self.log(f"E-mail enviado (etapa individual) para {', '.join(plan.recipients)}.")
            self.history.add_record(
                cs_name=plan.cs_name,
                nota_marker=nota_marker or "X",
                patients_count=len(plan.patients),
                d2_count=len(plan.d2_records),
                email_sent=True,
                recipients=plan.recipients,
                sheet_updated=False,
                status="somente_email",
            )
            self.after(0, self._render_history_tab)
            self._show_info("E-mail enviado", f"E-mail enviado para {', '.join(plan.recipients)}!")

        self._run_in_thread(_worker, "Enviando e-mail...")

    def _on_only_sheet(self) -> None:
        try:
            plan = self._build_live_plan()
        except Exception as exc:
            messagebox.showwarning("Atenção", str(exc))
            return
        nota_marker = self.entry_manual_nota.get().strip() or ("X" if not plan.requires_sies_note else "")
        if not nota_marker:
            messagebox.showwarning(
                "Informe o marcador",
                "Preencha o campo 'Nº Nota manual' (com o número da NFM ou 'X') antes de atualizar a planilha.",
            )
            return
        if not messagebox.askyesno(
            "Confirmar atualização da planilha",
            f"Gravar '{nota_marker}' em Nº da NOTA e alterar 'Autorizada' → 'Dose enviada' para "
            f"{len(plan.patients)} paciente(s) de {plan.cs_name}?",
        ):
            return

        def _worker():
            gs = self.config_mgr.data["google_sheets"]
            svc = GoogleSheetsService(
                service_account_path=self.config_mgr.resolve_path(gs["service_account_path"]),
                spreadsheet_id=gs["spreadsheet_id"],
                worksheet_name=gs.get("worksheet_name", ""),
            )
            n = svc.update_after_send(plan.patients, nota_marker)
            self.log(f"Planilha atualizada (etapa individual): {n} célula(s) gravadas com '{nota_marker}'.")
            self.history.add_record(
                cs_name=plan.cs_name,
                nota_marker=nota_marker,
                patients_count=len(plan.patients),
                d2_count=len(plan.d2_records),
                sheet_updated=True,
                status="somente_planilha",
            )
            self.after(0, self._render_history_tab)
            self._show_info("Planilha atualizada", f"{n} célula(s) atualizadas com sucesso!")

        self._run_in_thread(_worker, "Atualizando Google Sheets...")

    # ------------------------------------------------------------------
    # ABA 2: VACINAS (DE/PARA SIES)
    # ------------------------------------------------------------------
    def _build_vaccines_tab(self) -> None:
        self.tab_vac.grid_rowconfigure(1, weight=1)
        self.tab_vac.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(self.tab_vac)
        top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        ctk.CTkLabel(
            top,
            text="Configure quais vacinas exigem nota no SIES e qual insumo oficial marcar no SIES:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", padx=10, pady=8)
        ctk.CTkButton(top, text="💾 Salvar Vacinas", width=150, fg_color="#1f7a4c", command=self._save_vaccines_tab).pack(
            side="right", padx=6, pady=6
        )
        ctk.CTkButton(top, text="+ Adicionar Vacina", width=150, command=self._add_vaccine_row).pack(
            side="right", padx=6, pady=6
        )

        self.vac_scroll = ctk.CTkScrollableFrame(self.tab_vac)
        self.vac_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))

    def _sies_insumo_options(self) -> list[str]:
        opts = [""]
        for item in self.config_mgr.get_sies_insumos_catalog():
            opts.append(f"{item['insumo']} || {item['unidade']}")
        return opts

    def _render_vaccines_tab(self) -> None:
        for w in self.vac_scroll.winfo_children():
            w.destroy()
        self.vaccine_row_widgets.clear()

        hdr = ctk.CTkFrame(self.vac_scroll, fg_color="transparent")
        hdr.pack(fill="x", pady=(2, 6))
        for text, width in (
            ("Nome Planilha", 130),
            ("Nota SIES?", 85),
            ("Insumo Oficial no SIES (Nome || Unidade)", 430),
            ("Doses/Fr", 65),
            ("Aliases / Nomes no D2 (separados por vírgula)", 300),
            ("", 40),
        ):
            ctk.CTkLabel(hdr, text=text, width=width, anchor="w", font=ctk.CTkFont(weight="bold")).pack(
                side="left", padx=3
            )

        insumo_opts = self._sies_insumo_options()
        for vm in self.config_mgr.get_vaccines():
            self._append_vaccine_widget_row(vm, insumo_opts)

    def _append_vaccine_widget_row(self, vm: VaccineMapping, insumo_opts: list[str]) -> None:
        row = ctk.CTkFrame(self.vac_scroll)
        row.pack(fill="x", pady=3, padx=2)

        e_name = ctk.CTkEntry(row, width=130)
        e_name.insert(0, vm.nome_planilha)
        e_name.pack(side="left", padx=3, pady=4)

        v_sies = ctk.BooleanVar(value=vm.precisa_nota_sies)
        ctk.CTkCheckBox(row, text="Sim", width=85, variable=v_sies).pack(side="left", padx=3)

        combo_val = f"{vm.sies_insumo} || {vm.sies_unidade}" if vm.sies_insumo else ""
        if combo_val and combo_val not in insumo_opts:
            insumo_opts = [*insumo_opts, combo_val]
        cb_insumo = ctk.CTkComboBox(row, width=430, values=insumo_opts)
        cb_insumo.set(combo_val)
        cb_insumo.pack(side="left", padx=3)

        e_mult = ctk.CTkEntry(row, width=65)
        e_mult.insert(0, str(vm.doses_por_frasco))
        e_mult.pack(side="left", padx=3)

        e_aliases = ctk.CTkEntry(row, width=300)
        e_aliases.insert(0, ", ".join(vm.aliases))
        e_aliases.pack(side="left", padx=3, fill="x", expand=True)

        record = {
            "frame": row,
            "name": e_name,
            "precisa_sies": v_sies,
            "insumo_combo": cb_insumo,
            "mult": e_mult,
            "aliases": e_aliases,
        }

        def _remove():
            row.destroy()
            if record in self.vaccine_row_widgets:
                self.vaccine_row_widgets.remove(record)

        ctk.CTkButton(row, text="✕", width=34, fg_color="#8b2635", command=_remove).pack(side="left", padx=3)
        self.vaccine_row_widgets.append(record)

    def _add_vaccine_row(self) -> None:
        self._append_vaccine_widget_row(
            VaccineMapping(nome_planilha="", precisa_nota_sies=True),
            self._sies_insumo_options(),
        )

    def _save_vaccines_tab(self) -> None:
        new_list: list[VaccineMapping] = []
        for rec in self.vaccine_row_widgets:
            name = rec["name"].get().strip()
            if not name:
                continue
            combo_txt = rec["insumo_combo"].get().strip()
            if "||" in combo_txt:
                sies_ins, sies_uni = [p.strip() for p in combo_txt.split("||", 1)]
            else:
                sies_ins, sies_uni = combo_txt, ""
            try:
                mult = max(1, int(rec["mult"].get().strip() or "1"))
            except ValueError:
                mult = 1
            aliases = [a.strip() for a in rec["aliases"].get().split(",") if a.strip()]
            new_list.append(
                VaccineMapping(
                    nome_planilha=name,
                    precisa_nota_sies=bool(rec["precisa_sies"].get()),
                    sies_insumo=sies_ins,
                    sies_unidade=sies_uni,
                    doses_por_frasco=mult,
                    aliases=aliases,
                )
            )
        self.config_mgr.set_vaccines(new_list)
        self.log(f"Tabela de Vacinas salva ({len(new_list)} vacina(s)).")
        if self.selected_cs:
            self._rebuild_groups_and_refresh()
        messagebox.showinfo("Salvo", f"{len(new_list)} regras de vacinas salvas com sucesso!")

    # ------------------------------------------------------------------
    # ABA 3: UNIDADES / CSs E E-MAILS
    # ------------------------------------------------------------------
    def _build_cs_tab(self) -> None:
        self.tab_cs.grid_rowconfigure(1, weight=1)
        self.tab_cs.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(self.tab_cs)
        top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

        self.cs_tab_search_var = ctk.StringVar()
        self.cs_tab_search_var.trace_add("write", lambda *_: self._filter_cs_tab_rows())
        ctk.CTkEntry(
            top,
            width=260,
            placeholder_text="Buscar CS por nome ou código SIES...",
            textvariable=self.cs_tab_search_var,
        ).pack(side="left", padx=8, pady=6)

        ctk.CTkButton(top, text="💾 Salvar CSs e E-mails", width=180, fg_color="#1f7a4c", command=self._save_cs_tab).pack(
            side="right", padx=6, pady=6
        )
        ctk.CTkButton(top, text="+ Adicionar CS", width=130, command=self._add_cs_row).pack(
            side="right", padx=6, pady=6
        )

        self.cs_scroll = ctk.CTkScrollableFrame(self.tab_cs)
        self.cs_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))

    def _render_cs_tab(self) -> None:
        for w in self.cs_scroll.winfo_children():
            w.destroy()
        self.cs_row_widgets.clear()

        hdr = ctk.CTkFrame(self.cs_scroll, fg_color="transparent")
        hdr.pack(fill="x", pady=(2, 6))
        for text, width in (
            ("Nome na Planilha", 210),
            ("Cód. SIES", 85),
            ("Nome Oficial no SIES", 370),
            ("E-mail(s) do CS (separar por vírgula)", 420),
        ):
            ctk.CTkLabel(hdr, text=text, width=width, anchor="w", font=ctk.CTkFont(weight="bold")).pack(
                side="left", padx=3
            )

        for cs in self.config_mgr.get_cs_mappings():
            self._append_cs_widget_row(cs)

    def _append_cs_widget_row(self, cs: CSMapping) -> None:
        row = ctk.CTkFrame(self.cs_scroll)
        row.pack(fill="x", pady=2, padx=2)

        e_plan = ctk.CTkEntry(row, width=210)
        e_plan.insert(0, cs.nome_planilha)
        e_plan.pack(side="left", padx=3, pady=3)

        e_code = ctk.CTkEntry(row, width=85)
        e_code.insert(0, cs.sies_codigo)
        e_code.pack(side="left", padx=3)

        e_sies = ctk.CTkEntry(row, width=370)
        e_sies.insert(0, cs.sies_nome)
        e_sies.pack(side="left", padx=3)

        e_mail = ctk.CTkEntry(row, width=420, placeholder_text="cs...@floripa.sc.gov.br")
        e_mail.insert(0, cs.emails)
        e_mail.pack(side="left", padx=3, fill="x", expand=True)

        self.cs_row_widgets.append(
            {"frame": row, "plan": e_plan, "code": e_code, "sies": e_sies, "mail": e_mail}
        )

    def _filter_cs_tab_rows(self) -> None:
        q = normalize_text(self.cs_tab_search_var.get())
        for rec in self.cs_row_widgets:
            hay = normalize_text(f"{rec['plan'].get()} {rec['code'].get()} {rec['sies'].get()} {rec['mail'].get()}")
            if not q or q in hay:
                rec["frame"].pack(fill="x", pady=2, padx=2)
            else:
                rec["frame"].pack_forget()

    def _add_cs_row(self) -> None:
        self._append_cs_widget_row(CSMapping(nome_planilha="", sies_codigo="", sies_nome="", emails=""))

    def _save_cs_tab(self) -> None:
        new_list: list[CSMapping] = []
        for rec in self.cs_row_widgets:
            plan_name = rec["plan"].get().strip()
            sies_code = rec["code"].get().strip()
            sies_name = rec["sies"].get().strip()
            emails = rec["mail"].get().strip()
            if not plan_name and not sies_code:
                continue
            new_list.append(
                CSMapping(
                    nome_planilha=plan_name,
                    sies_codigo=sies_code,
                    sies_nome=sies_name,
                    emails=emails,
                )
            )
        self.config_mgr.set_cs_mappings(new_list)
        self.log(f"Cadastro de Unidades/CSs salvo ({len(new_list)} registros).")
        if self.selected_cs:
            self._rebuild_groups_and_refresh()
        messagebox.showinfo("Salvo", f"{len(new_list)} unidades salvas com sucesso!")

    # ------------------------------------------------------------------
    # ABA 4: HISTÓRICO
    # ------------------------------------------------------------------
    def _build_history_tab(self) -> None:
        self.tab_hist.grid_rowconfigure(1, weight=1)
        self.tab_hist.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(self.tab_hist)
        top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        ctk.CTkLabel(
            top, text="Histórico Local de Notas Emitidas, E-mails e Atualizações", font=ctk.CTkFont(weight="bold")
        ).pack(side="left", padx=10, pady=8)
        ctk.CTkButton(top, text="🔄 Atualizar", width=110, command=self._render_history_tab).pack(
            side="right", padx=6, pady=6
        )

        self.hist_scroll = ctk.CTkScrollableFrame(self.tab_hist)
        self.hist_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))

    def _render_history_tab(self) -> None:
        for w in self.hist_scroll.winfo_children():
            w.destroy()

        records = self.history.load_all()
        if not records:
            ctk.CTkLabel(self.hist_scroll, text="Nenhuma execução registrada ainda.", text_color="gray").pack(pady=24)
            return

        for rec in records[:100]:
            card = ctk.CTkFrame(self.hist_scroll)
            card.pack(fill="x", padx=4, pady=4)
            summary = (
                f"{rec.get('timestamp', '')}  |  CS: {rec.get('cs_name', '')}  |  "
                f"Nota/Marcador: {rec.get('nota_marker', '—')}  |  Pedido: {rec.get('cd_pedido', '—')}\n"
                f"Planilha: {rec.get('patients_count', 0)} pacte(s) · D2: {rec.get('d2_count', 0)}  |  "
                f"E-mail: {'Sim' if rec.get('email_sent') else 'Não'}  |  "
                f"Planilha Atualizada: {'Sim' if rec.get('sheet_updated') else 'Não'}  |  "
                f"Status: {rec.get('status', '')}"
            )
            if rec.get("notes"):
                summary += f"\nObs/Erro: {rec['notes']}"
            ctk.CTkLabel(card, text=summary, justify="left", anchor="w").pack(
                side="left", fill="x", expand=True, padx=10, pady=6
            )

            pdf_path = rec.get("pdf_path", "")
            if pdf_path and Path(pdf_path).exists():
                btns = ctk.CTkFrame(card, fg_color="transparent")
                btns.pack(side="right", padx=8)
                ctk.CTkButton(
                    btns,
                    text="Abrir PDF",
                    width=85,
                    command=lambda p=pdf_path: os.startfile(p) if os.name == "nt" else webbrowser.open(Path(p).as_uri()),
                ).pack(side="left", padx=3)
                ctk.CTkButton(
                    btns,
                    text="Imprimir",
                    width=85,
                    fg_color="#355c7d",
                    command=lambda p=pdf_path: print_pdf_windows(Path(p), self.log),
                ).pack(side="left", padx=3)

    # ------------------------------------------------------------------
    # ABA 5: CONFIGURAÇÕES & TESTES DE CONEXÃO
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> None:
        self.tab_cfg.grid_rowconfigure(0, weight=1)
        self.tab_cfg.grid_columnconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(self.tab_cfg)
        scroll.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        scroll.grid_columnconfigure(0, weight=1)

        # 1. Google Sheets
        f_gs = ctk.CTkFrame(scroll)
        f_gs.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        f_gs.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(f_gs, text="1. Google Sheets (Service Account JSON)", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 6)
        )

        ctk.CTkLabel(f_gs, text="ID da Planilha:").grid(row=1, column=0, sticky="w", padx=10, pady=4)
        self.cfg_sheet_id = ctk.CTkEntry(f_gs)
        self.cfg_sheet_id.grid(row=1, column=1, columnspan=2, sticky="ew", padx=8, pady=4)

        ctk.CTkLabel(f_gs, text="Nome da Aba (vazio = 1ª aba):").grid(row=2, column=0, sticky="w", padx=10, pady=4)
        self.cfg_sheet_tab = ctk.CTkEntry(f_gs)
        self.cfg_sheet_tab.grid(row=2, column=1, columnspan=2, sticky="ew", padx=8, pady=4)

        ctk.CTkLabel(f_gs, text="Arquivo Service Account (.json):").grid(row=3, column=0, sticky="w", padx=10, pady=4)
        self.cfg_sa_path = ctk.CTkEntry(f_gs)
        self.cfg_sa_path.grid(row=3, column=1, sticky="ew", padx=8, pady=4)
        ctk.CTkButton(f_gs, text="Procurar...", width=100, command=self._browse_sa_json).grid(
            row=3, column=2, padx=(0, 8), pady=4
        )
        ctk.CTkButton(f_gs, text="🔌 Testar Planilha Google", width=190, command=self._test_sheets).grid(
            row=4, column=1, sticky="w", padx=8, pady=(6, 10)
        )

        # 2. E-mail SMTP
        f_em = ctk.CTkFrame(scroll)
        f_em.grid(row=1, column=0, sticky="ew", padx=6, pady=6)
        f_em.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            f_em, text="2. E-mail (Gmail / Google Workspace — SMTP com Senha de App)", font=ctk.CTkFont(size=15, weight="bold")
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 6))

        fields_em = [
            ("Nome do Remetente:", "cfg_em_name", False),
            ("E-mail Remetente:", "cfg_em_addr", False),
            ("Senha de App (16 dígitos):", "cfg_em_pass", True),
            ("Servidor SMTP:", "cfg_em_host", False),
            ("Porta SMTP (587 TLS / 465 SSL):", "cfg_em_port", False),
            ("Assunto Padrão:", "cfg_em_subj", False),
            ("Cópia (CC, opcional):", "cfg_em_cc", False),
            ("Rodapé de Aviso:", "cfg_em_footer", False),
        ]
        for idx, (label, attr, secret) in enumerate(fields_em, start=1):
            ctk.CTkLabel(f_em, text=label).grid(row=idx, column=0, sticky="w", padx=10, pady=4)
            entry = ctk.CTkEntry(f_em, show="*" if secret else "")
            entry.grid(row=idx, column=1, sticky="ew", padx=8, pady=4)
            setattr(self, attr, entry)

        ctk.CTkLabel(f_em, text="Assinatura (múltiplas linhas):").grid(
            row=len(fields_em) + 1, column=0, sticky="nw", padx=10, pady=4
        )
        self.cfg_em_sig = ctk.CTkTextbox(f_em, height=64)
        self.cfg_em_sig.grid(row=len(fields_em) + 1, column=1, sticky="ew", padx=8, pady=4)

        ctk.CTkButton(f_em, text="🔌 Testar Conexão SMTP", width=190, command=self._test_smtp).grid(
            row=len(fields_em) + 2, column=1, sticky="w", padx=8, pady=(6, 10)
        )

        # 3. SIES
        f_sies = ctk.CTkFrame(scroll)
        f_sies.grid(row=2, column=0, sticky="ew", padx=6, pady=6)
        f_sies.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(f_sies, text="3. SIES (sies.saude.gov.br — Playwright)", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 6)
        )

        fields_sies = [
            ("URL Login SIES:", "cfg_sies_url", False),
            ("Usuário SIES (deixe vazio para digitar na hora):", "cfg_sies_user", False),
            ("Senha SIES (opcional):", "cfg_sies_pass", True),
            ("Observação padrão na NFM:", "cfg_sies_obs", False),
            ("Pasta para salvar PDFs das notas:", "cfg_sies_pdf_dir", False),
            ("Timeout por tela (segundos — recomendado 90):", "cfg_sies_timeout", False),
        ]
        for idx, (label, attr, secret) in enumerate(fields_sies, start=1):
            ctk.CTkLabel(f_sies, text=label).grid(row=idx, column=0, sticky="w", padx=10, pady=4)
            entry = ctk.CTkEntry(f_sies, show="*" if secret else "")
            entry.grid(row=idx, column=1, sticky="ew", padx=8, pady=4)
            setattr(self, attr, entry)

        ctk.CTkButton(f_sies, text="🔌 Testar Abertura do SIES", width=190, command=self._test_sies).grid(
            row=len(fields_sies) + 1, column=1, sticky="w", padx=8, pady=(6, 10)
        )

        # Botão Salvar Geral
        ctk.CTkButton(
            scroll,
            text="💾 Salvar Todas as Configurações",
            height=40,
            fg_color="#1f7a4c",
            hover_color="#165c38",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._save_settings_from_ui,
        ).grid(row=3, column=0, sticky="ew", padx=6, pady=10)

    def _browse_sa_json(self) -> None:
        path = filedialog.askopenfilename(
            title="Selecionar JSON da Service Account do Google",
            filetypes=[("JSON", "*.json"), ("Todos", "*.*")],
        )
        if path:
            self.cfg_sa_path.delete(0, "end")
            self.cfg_sa_path.insert(0, path)

    def _load_settings_into_ui(self) -> None:
        gs = self.config_mgr.data["google_sheets"]
        self.cfg_sheet_id.delete(0, "end")
        self.cfg_sheet_id.insert(0, gs.get("spreadsheet_id", ""))
        self.cfg_sheet_tab.delete(0, "end")
        self.cfg_sheet_tab.insert(0, gs.get("worksheet_name", ""))
        self.cfg_sa_path.delete(0, "end")
        self.cfg_sa_path.insert(0, gs.get("service_account_path", ""))

        em = self.config_mgr.data["email"]
        self.cfg_em_name.insert(0, em.get("sender_name", ""))
        self.cfg_em_addr.insert(0, em.get("sender_email", ""))
        self.cfg_em_pass.insert(0, em.get("app_password", ""))
        self.cfg_em_host.insert(0, em.get("smtp_host", "smtp.gmail.com"))
        self.cfg_em_port.insert(0, str(em.get("smtp_port", 587)))
        self.cfg_em_subj.insert(0, em.get("subject_template", ""))
        self.cfg_em_cc.insert(0, em.get("cc_emails", ""))
        self.cfg_em_footer.insert(0, em.get("footer_note", ""))
        self.cfg_em_sig.insert("1.0", em.get("signature", "Atenciosamente,\nEquipe de Imunização"))

        si = self.config_mgr.data["sies"]
        self.cfg_sies_url.insert(0, si.get("url", "http://sies.saude.gov.br/senha.asp"))
        self.cfg_sies_user.insert(0, si.get("username", ""))
        self.cfg_sies_pass.insert(0, si.get("password", ""))
        self.cfg_sies_obs.insert(0, si.get("default_obs_nfm", "Nomes dos pacientes enviados por e-mail."))
        self.cfg_sies_pdf_dir.insert(0, si.get("pdf_dir", "notas_pdf"))
        self.cfg_sies_timeout.insert(0, str(si.get("timeout_seconds", 90)))
        self.var_assisted.set(bool(si.get("assisted_mode", True)))
        self.var_auto_print.set(bool(si.get("auto_print", True)))

    def _save_settings_from_ui(self, silent: bool = False) -> None:
        self.config_mgr.data["google_sheets"].update(
            {
                "spreadsheet_id": self.cfg_sheet_id.get().strip(),
                "worksheet_name": self.cfg_sheet_tab.get().strip(),
                "service_account_path": self.cfg_sa_path.get().strip(),
            }
        )
        try:
            port = int(self.cfg_em_port.get().strip() or "587")
        except ValueError:
            port = 587
        self.config_mgr.data["email"].update(
            {
                "sender_name": self.cfg_em_name.get().strip(),
                "sender_email": self.cfg_em_addr.get().strip(),
                "app_password": self.cfg_em_pass.get().strip(),
                "smtp_host": self.cfg_em_host.get().strip() or "smtp.gmail.com",
                "smtp_port": port,
                "subject_template": self.cfg_em_subj.get().strip(),
                "cc_emails": self.cfg_em_cc.get().strip(),
                "footer_note": self.cfg_em_footer.get().strip(),
                "signature": self.cfg_em_sig.get("1.0", "end").strip(),
            }
        )
        try:
            timeout = max(30, int(self.cfg_sies_timeout.get().strip() or "90"))
        except ValueError:
            timeout = 90
        self.config_mgr.data["sies"].update(
            {
                "url": self.cfg_sies_url.get().strip() or "http://sies.saude.gov.br/senha.asp",
                "username": self.cfg_sies_user.get().strip(),
                "password": self.cfg_sies_pass.get().strip(),
                "default_obs_nfm": self.cfg_sies_obs.get().strip(),
                "pdf_dir": self.cfg_sies_pdf_dir.get().strip() or "notas_pdf",
                "timeout_seconds": timeout,
                "assisted_mode": bool(self.var_assisted.get()),
                "auto_print": bool(self.var_auto_print.get()),
            }
        )
        self.config_mgr.save()
        self.log("Configurações salvas em config/settings.json.")
        if not silent:
            messagebox.showinfo("Salvo", "Configurações salvas localmente com sucesso!")

    def _test_sheets(self) -> None:
        self._save_settings_from_ui(silent=True)

        def _worker():
            gs = self.config_mgr.data["google_sheets"]
            svc = GoogleSheetsService(
                service_account_path=self.config_mgr.resolve_path(gs["service_account_path"]),
                spreadsheet_id=gs["spreadsheet_id"],
                worksheet_name=gs.get("worksheet_name", ""),
            )
            res = svc.test_connection()
            self.log("Teste Google Sheets OK.")
            self._show_info("Google Sheets OK", res)

        self._run_in_thread(_worker, "Testando Google Sheets...")

    def _test_smtp(self) -> None:
        self._save_settings_from_ui(silent=True)

        def _worker():
            res = EmailService(self.config_mgr.data["email"]).test_connection()
            self.log("Teste SMTP OK.")
            self._show_info("SMTP OK", res)

        self._run_in_thread(_worker, "Testando SMTP Gmail...")

    def _test_sies(self) -> None:
        self._save_settings_from_ui(silent=True)

        def _worker():
            si = self.config_mgr.data["sies"]
            bot = SiesBot(
                sies_cfg=si,
                pdf_dir=self.config_mgr.resolve_path(si.get("pdf_dir", "notas_pdf")),
                log_fn=self.log,
            )
            res = bot.test_open_login()
            self.log("Teste SIES OK.")
            self._show_info("SIES OK", res)

        self._run_in_thread(_worker, "Testando SIES via Playwright...")


def launch_app() -> None:
    app = RoboApp()
    app.mainloop()
