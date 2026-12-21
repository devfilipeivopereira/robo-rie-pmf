"""
Painel CRIE — Interface Limpa em 4 Etapas (Triagem, Go.Data, Avaliações e Oficial 2026)
=======================================================================================
  Etapa 1: Triar, conferir cadernetas/prescrições e codificar (ORIGINAL -> CODIFICADO)
  Etapa 2: Digitar casos aprovados no Go.Data (grava Status, Data/Hora e ID Go.Data)
  Etapa 3: Conferir Avaliações no Go.Data (CODIFICADO + aba acompanhamento)
  Etapa 4: Atualizar Planilha Oficial 2026 (Respostas 2026 + Inseridos no SIALE)

Configurações (login Go.Data, limite opcional, modo navegador, chave Gemini opcional)
ficam guardadas no botão discreto 'Config' e salvas em 'config_painel.json'.
"""

import json
import os
import queue
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

os.chdir(BASE_DIR)

from env_loader import carregar_env

carregar_env(BASE_DIR)

SPREADSHEET_ID = (
    os.environ.get("SPREADSHEET_TRABALHO_ID", "").strip()
    or os.environ.get("SPREADSHEET_ID", "").strip()
)
URL_PLANILHA = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit" if SPREADSHEET_ID else "https://docs.google.com/spreadsheets/"
URL_GODATA = os.environ.get("GODATA_BASE_URL", "https://godata.saude.sc.gov.br").strip()
ARQUIVO_CREDENCIAIS = os.path.join(BASE_DIR, os.environ.get("GOOGLE_CREDENTIALS_FILE", "credenciais.json").strip())
ARQUIVO_CONFIG = os.path.join(BASE_DIR, "config_painel.json")
ARQUIVO_ULTIMO_LOG = os.path.join(BASE_DIR, "ultimo_log.txt")
PASTA_LOGS = os.path.join(BASE_DIR, "logs")


def carregar_config() -> dict:
    padrao = {
        "godata_user": os.environ.get("GODATA_USER", ""),
        "godata_pass": os.environ.get("GODATA_PASS", ""),
        "mostrar_navegador": False,
        "limite_casos": "",
        "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
    }
    if os.path.exists(ARQUIVO_CONFIG):
        try:
            with open(ARQUIVO_CONFIG, "r", encoding="utf-8") as f:
                salvo = json.load(f)
            if isinstance(salvo, dict):
                padrao.update(salvo)
        except Exception:
            pass
    return padrao


def salvar_config(cfg: dict):
    with open(ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ============================================================================
# MODO WORKER (subprocesso executado pelo próprio .exe)
# ============================================================================
def _executar_modo_worker(args: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except Exception:
        pass

    acao = args[0] if args else ""

    if acao == "contadores":
        return _worker_contadores()

    if acao in ("triagem", "triagem_dry", "atualizar_godata"):
        import triagem_planilha as tr

        if acao == "atualizar_godata":
            tr.carregar_listas_godata(forcar_atualizacao=True)
            print("[OK] Listas oficiais do Go.Data atualizadas!")
            return 0
        tr.executar_triagem(
            dry_run=(acao == "triagem_dry"),
            atualizar_godata=False,
            validar_downloads=True,
        )
        return 0

    if acao == "digitar":
        import teste_pessoal as tp

        tp.main()
        return 0

    if acao == "preencher_ids":
        import teste_pessoal as tp

        tp.preencher_ids_faltantes_godata()
        return 0

    if acao == "atualizar_oficial":
        import atualizar_planilha_oficial_2026 as aof

        aof.atualizar_planilha_oficial_2026(dry_run=False)
        return 0

    if acao == "conferir_avaliacoes":
        import conferir_avaliacoes_godata as ca

        ca.conferir_avaliacoes_godata(dry_run=False)
        return 0

    print(f"[ERRO] Ação desconhecida: {acao}")
    return 2


def _worker_contadores() -> int:
    import gspread
    from google.oauth2.service_account import Credentials
    import teste_pessoal as tp
    import triagem_planilha as tr

    creds = Credentials.from_service_account_file(
        ARQUIVO_CREDENCIAIS,
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    sh = gspread.authorize(creds).open_by_key(SPREADSHEET_ID)

    orig_rows = sh.worksheet("ORIGINAL").get_all_values()
    novos_orig = 0
    total_orig = 0
    if len(orig_rows) >= 2:
        hdr_o = orig_rows[0]
        idx_nome_o = hdr_o.index("Nome do paciente") if "Nome do paciente" in hdr_o else 1
        idx_marc = tr._encontrar_coluna_marcador(hdr_o)
        for r in orig_rows[1:]:
            nome = r[idx_nome_o].strip() if idx_nome_o < len(r) else ""
            if not nome:
                continue
            total_orig += 1
            marc = r[idx_marc].strip() if (idx_marc is not None and idx_marc < len(r)) else ""
            if not marc:
                novos_orig += 1

    ws_cod = sh.worksheet("CODIFICADO")
    linhas_cod = tp.ler_linhas_planilha_aba(ws_cod)
    prontos_godata = 0
    inseridos = 0
    inseridos_com_id = 0
    falhas = 0

    for _nl, d in linhas_cod:
        if not tp.linha_tem_dados_minimos(d):
            continue
        st_robo = tp.normalizar_texto(d.get(tp.COL_STATUS_ROBO, ""))
        id_gd = str(d.get(tp.COL_ID_GODATA, "")).strip()
        if st_robo.startswith("inserido"):
            inseridos += 1
            if id_gd:
                inseridos_com_id += 1
        else:
            if "nao inserido" in st_robo:
                falhas += 1
            if tp.linha_precisa_rodar_status(d):
                prontos_godata += 1

    res = {
        "total_orig": total_orig,
        "novos_orig": novos_orig,
        "prontos_godata": prontos_godata,
        "inseridos": inseridos,
        "inseridos_com_id": inseridos_com_id,
        "falhas": falhas,
        "atualizado_em": datetime.now().strftime("%H:%M:%S"),
    }
    print("CONTADORES_JSON:" + json.dumps(res, ensure_ascii=False))
    return 0


# ============================================================================
# INTERFACE GRÁFICA LIMPA (2 ETAPAS)
# ============================================================================
def iniciar_interface():
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    class PainelCRIEApp:
        def __init__(self, root: tk.Tk):
            self.root = root
            self.root.title("Painel CRIE — Go.Data")
            self.root.geometry("1000x710")
            self.root.minsize(880, 660)
            self.root.configure(bg="#F4F7FB")

            self.cfg = carregar_config()
            self.proc_atual: subprocess.Popen | None = None
            self.fila_log: queue.Queue = queue.Queue()
            self.contadores: dict = {}
            self.tarefa_em_andamento = False
            self.botoes_acao: list[tk.Button] = []

            self._configurar_estilos()
            self._construir_layout()
            self._verificar_inicial()
            self.root.protocol("WM_DELETE_WINDOW", self._ao_fechar)

            self.root.after(100, self._processar_fila_log)
            self.root.after(250, self.atualizar_contadores)

        def _configurar_estilos(self):
            style = ttk.Style()
            try:
                style.theme_use("clam")
            except Exception:
                pass
            style.configure("TProgressbar", thickness=6, troughcolor="#DCE6F2", background="#1B6EC2")

        def _construir_layout(self):
            # --- CABEÇALHO LIMPO ---
            header = tk.Frame(self.root, bg="#12457A", height=56)
            header.pack(fill="x", side="top")
            header.pack_propagate(False)

            tk.Label(
                header,
                text="Painel CRIE — Go.Data",
                font=("Segoe UI", 14, "bold"),
                fg="#FFFFFF",
                bg="#12457A",
            ).pack(side="left", padx=18)

            nav = tk.Frame(header, bg="#12457A")
            nav.pack(side="right", padx=14)
            self._btn_top(nav, "Planilha", lambda: webbrowser.open(URL_PLANILHA)).pack(side="left", padx=3)
            self._btn_top(nav, "Go.Data", lambda: webbrowser.open(URL_GODATA)).pack(side="left", padx=3)
            self.btn_refresh = self._btn_top(nav, "↻ Atualizar", self.atualizar_contadores)
            self.btn_refresh.pack(side="left", padx=3)
            self._btn_top(nav, "⚙ Config", self.abrir_configuracoes).pack(side="left", padx=(6, 0))

            # --- 3 INDICADORES COMPACTOS ---
            kpi_bar = tk.Frame(self.root, bg="#F4F7FB")
            kpi_bar.pack(fill="x", padx=16, pady=(10, 10))
            for i in range(3):
                kpi_bar.columnconfigure(i, weight=1, uniform="kpi")

            self.kpi_novos = self._criar_kpi(kpi_bar, 0, "NOVOS PARA TRIAR", "#1B6EC2", "#FFFFFF")
            self.kpi_prontos = self._criar_kpi(kpi_bar, 1, "PRONTOS PARA O GO.DATA", "#1E7E34", "#FFFFFF")
            self.kpi_inseridos = self._criar_kpi(kpi_bar, 2, "INSERIDOS NO GO.DATA", "#0F6B75", "#FFFFFF")

            # --- CORPO: ESQUERDA (2 ETAPAS) | DIREITA (LOG AO VIVO) ---
            corpo = tk.Frame(self.root, bg="#F4F7FB")
            corpo.pack(fill="both", expand=True, padx=16, pady=(0, 14))
            corpo.columnconfigure(0, weight=0, minsize=385)
            corpo.columnconfigure(1, weight=1, minsize=420)
            corpo.rowconfigure(0, weight=1)

            left = tk.Frame(corpo, bg="#F4F7FB")
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

            # --- ETAPA 1: TRIAGEM + CONFERÊNCIA DE ANEXOS + CODIFICAÇÃO ---
            c1 = self._criar_card(left, "1", "Triar, Conferir Anexos e Codificar", "#1B6EC2")
            tk.Label(
                c1,
                text="Confere cadernetas/prescrições na ORIGINAL e codifica.",
                font=("Segoe UI", 9),
                fg="#52647A",
                bg="#FFFFFF",
                wraplength=355,
                justify="left",
            ).pack(anchor="w", pady=(0, 6))

            row1 = tk.Frame(c1, bg="#FFFFFF")
            row1.pack(fill="x")
            self._btn(row1, "▶ Executar Triagem", self.executar_triagem, bg="#1B6EC2", pady=5).pack(side="left", padx=(0, 8))
            self._btn(row1, "Simular", self.simular_triagem, bg="#EDF2F7", fg="#1B2A41", bold=False, pady=5).pack(side="left")

            # --- ETAPA 2: DIGITAR NO GO.DATA ---
            c2 = self._criar_card(left, "2", "Digitar Aprovados no Go.Data", "#1E7E34")
            tk.Label(
                c2,
                text="Envia casos liberados e grava Status, Data/Hora e ID.",
                font=("Segoe UI", 9),
                fg="#52647A",
                bg="#FFFFFF",
                wraplength=355,
                justify="left",
            ).pack(anchor="w", pady=(0, 6))

            row2 = tk.Frame(c2, bg="#FFFFFF")
            row2.pack(fill="x")
            self._btn(row2, "▶ Enviar para o Go.Data", self.executar_digitacao, bg="#1E7E34", pady=5).pack(side="left", padx=(0, 8))
            self.btn_parar = tk.Button(
                row2,
                text="■ Parar",
                command=self.interromper_execucao,
                bg="#C62828",
                fg="#FFFFFF",
                activebackground="#A31F1F",
                activeforeground="#FFFFFF",
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                padx=12,
                pady=5,
                state="disabled",
                cursor="hand2",
            )
            self.btn_parar.pack(side="left")

            # --- ETAPA 3: CONFERIR AVALIAÇÕES GO.DATA -> ACOMPANHAMENTO ---
            c3 = self._criar_card(left, "3", "Conferir Avaliações no Go.Data", "#5B4B8A")
            tk.Label(
                c3,
                text="Atualiza CODIFICADO e repassa Aprazados/Negados.",
                font=("Segoe UI", 9),
                fg="#52647A",
                bg="#FFFFFF",
                wraplength=355,
                justify="left",
            ).pack(anchor="w", pady=(0, 6))
            row3 = tk.Frame(c3, bg="#FFFFFF")
            row3.pack(fill="x")
            self._btn(row3, "▶ Conferir Avaliações", self.executar_conferir_avaliacoes, bg="#5B4B8A", pady=5).pack(side="left")

            # --- ETAPA 4: ATUALIZAR PLANILHA OFICIAL 2026 ---
            c4 = self._criar_card(left, "4", "Atualizar Planilha Oficial 2026", "#0F6B75")
            tk.Label(
                c4,
                text="Repassa Sim/Não, inseridos e avaliações (Atendido/Negado/Pendente).",
                font=("Segoe UI", 9),
                fg="#52647A",
                bg="#FFFFFF",
                wraplength=355,
                justify="left",
            ).pack(anchor="w", pady=(0, 6))
            row4 = tk.Frame(c4, bg="#FFFFFF")
            row4.pack(fill="x")
            self._btn(row4, "▶ Atualizar Planilha Oficial 2026", self.executar_atualizar_oficial, bg="#0F6B75", pady=5).pack(side="left")

            # --- ATALHOS DISCRETOS ---
            util = tk.Frame(left, bg="#F4F7FB")
            util.pack(fill="x", side="bottom", pady=(4, 0))
            self._btn(util, "Preencher IDs", self.executar_preencher_ids, bg="#E6EEF7", fg="#1B2A41", bold=False, pady=6).pack(side="left", padx=(0, 6))
            self._btn(util, "Último Log", self.abrir_ultimo_log, bg="#E6EEF7", fg="#1B2A41", bold=False, registrar=False, pady=6).pack(side="left", padx=(0, 6))
            self._btn(util, "Pasta Logs", self.abrir_pasta_logs, bg="#E6EEF7", fg="#1B2A41", bold=False, registrar=False, pady=6).pack(side="left")

            # --- PAINEL DIREITO: LOG AO VIVO ---
            right = tk.Frame(corpo, bg="#FFFFFF", highlightbackground="#D8E2EE", highlightthickness=1)
            right.grid(row=0, column=1, sticky="nsew")

            topo_log = tk.Frame(right, bg="#FFFFFF")
            topo_log.pack(fill="x", padx=14, pady=(12, 6))
            tk.Label(
                topo_log,
                text="Acompanhamento",
                font=("Segoe UI", 10, "bold"),
                fg="#1B2A41",
                bg="#FFFFFF",
            ).pack(side="left")
            self.lbl_status = tk.Label(
                topo_log,
                text="● Pronto",
                font=("Segoe UI", 9, "bold"),
                fg="#1E7E34",
                bg="#FFFFFF",
            )
            self.lbl_status.pack(side="right")

            self.progress = ttk.Progressbar(right, mode="indeterminate")
            self.progress.pack(fill="x", padx=14, pady=(0, 8))

            self.txt_log = scrolledtext.ScrolledText(
                right,
                wrap="word",
                font=("Consolas", 9),
                bg="#0F172A",
                fg="#E2E8F0",
                relief="flat",
                padx=10,
                pady=8,
            )
            self.txt_log.pack(fill="both", expand=True, padx=14, pady=(0, 8))
            self.txt_log.tag_configure("ok", foreground="#4ADE80")
            self.txt_log.tag_configure("aviso", foreground="#FBBF24")
            self.txt_log.tag_configure("erro", foreground="#F87171", font=("Consolas", 9, "bold"))
            self.txt_log.tag_configure("titulo", foreground="#60A5FA", font=("Consolas", 9, "bold"))
            self.txt_log.configure(state="disabled")

            rod_log = tk.Frame(right, bg="#FFFFFF")
            rod_log.pack(fill="x", padx=14, pady=(0, 10))
            self.lbl_hora = tk.Label(rod_log, text="", font=("Segoe UI", 8), fg="#6B7C93", bg="#FFFFFF")
            self.lbl_hora.pack(side="left")
            tk.Button(
                rod_log, text="Copiar", command=self._copiar_log, bg="#EDF2F7", fg="#1B2A41",
                relief="flat", font=("Segoe UI", 8), padx=10, pady=4, cursor="hand2"
            ).pack(side="right", padx=(6, 0))
            tk.Button(
                rod_log, text="Limpar", command=self._limpar_log, bg="#EDF2F7", fg="#1B2A41",
                relief="flat", font=("Segoe UI", 8), padx=10, pady=4, cursor="hand2"
            ).pack(side="right")

        def _btn_top(self, parent, texto, cmd):
            return tk.Button(
                parent,
                text=texto,
                command=cmd,
                bg="#1E5EA0",
                fg="#FFFFFF",
                activebackground="#2773C2",
                activeforeground="#FFFFFF",
                font=("Segoe UI", 9),
                relief="flat",
                padx=10,
                pady=4,
                cursor="hand2",
            )

        def _criar_kpi(self, parent, col, titulo, cor_num, cor_bg):
            card = tk.Frame(parent, bg=cor_bg, highlightbackground="#D8E2EE", highlightthickness=1)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0 if col == 2 else 6))
            tk.Label(card, text=titulo, font=("Segoe UI", 8, "bold"), fg="#6B7C93", bg=cor_bg).pack(
                anchor="w", padx=14, pady=(7, 0)
            )
            lbl_num = tk.Label(card, text="—", font=("Segoe UI", 18, "bold"), fg=cor_num, bg=cor_bg)
            lbl_num.pack(anchor="w", padx=14, pady=(0, 6))
            return lbl_num

        def _criar_card(self, parent, numero: str, titulo: str, cor: str):
            card = tk.Frame(parent, bg="#FFFFFF", highlightbackground="#D8E2EE", highlightthickness=1)
            card.pack(fill="x", pady=(0, 7))

            topo = tk.Frame(card, bg="#FFFFFF")
            topo.pack(fill="x", padx=12, pady=(8, 2))
            tk.Label(
                topo, text=numero, font=("Segoe UI", 9, "bold"), fg="#FFFFFF", bg=cor, width=2, pady=1
            ).pack(side="left")
            tk.Label(
                topo, text=titulo, font=("Segoe UI", 10, "bold"), fg="#1B2A41", bg="#FFFFFF"
            ).pack(side="left", padx=(8, 0))

            corpo = tk.Frame(card, bg="#FFFFFF")
            corpo.pack(fill="x", padx=12, pady=(2, 9))
            return corpo

        def _btn(self, parent, texto, cmd, bg="#1B6EC2", fg="#FFFFFF", bold=True, registrar=True, pady=8):
            b = tk.Button(
                parent,
                text=texto,
                command=cmd,
                bg=bg,
                fg=fg,
                activebackground=bg,
                activeforeground=fg,
                font=("Segoe UI", 9, "bold" if bold else "normal"),
                relief="flat",
                padx=14,
                pady=pady,
                cursor="hand2",
            )
            if registrar:
                self.botoes_acao.append(b)
            return b

        # --- JANELA DE CONFIGURAÇÕES ---
        def abrir_configuracoes(self):
            win = tk.Toplevel(self.root)
            win.title("Configurações")
            win.geometry("430x320")
            win.resizable(False, False)
            win.configure(bg="#FFFFFF")
            win.transient(self.root)
            win.grab_set()

            pad = tk.Frame(win, bg="#FFFFFF")
            pad.pack(fill="both", expand=True, padx=18, pady=14)
            pad.columnconfigure(1, weight=1)

            v_user = tk.StringVar(value=self.cfg.get("godata_user", ""))
            v_pass = tk.StringVar(value=self.cfg.get("godata_pass", ""))
            v_lim = tk.StringVar(value=str(self.cfg.get("limite_casos", "")))
            v_nav = tk.BooleanVar(value=bool(self.cfg.get("mostrar_navegador", False)))
            v_gem = tk.StringVar(value=self.cfg.get("gemini_api_key", ""))

            tk.Label(pad, text="Usuário Go.Data:", font=("Segoe UI", 9), bg="#FFFFFF").grid(row=0, column=0, sticky="w", pady=5)
            tk.Entry(pad, textvariable=v_user, font=("Segoe UI", 9), relief="solid", bd=1).grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=5)

            tk.Label(pad, text="Senha Go.Data:", font=("Segoe UI", 9), bg="#FFFFFF").grid(row=1, column=0, sticky="w", pady=5)
            tk.Entry(pad, textvariable=v_pass, show="•", font=("Segoe UI", 9), relief="solid", bd=1).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=5)

            tk.Label(pad, text="Limite por lote:", font=("Segoe UI", 9), bg="#FFFFFF").grid(row=2, column=0, sticky="w", pady=5)
            tk.Entry(pad, textvariable=v_lim, font=("Segoe UI", 9), relief="solid", bd=1).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=5)

            tk.Label(pad, text="Chave Gemini (opcional):", font=("Segoe UI", 9), bg="#FFFFFF").grid(row=3, column=0, sticky="w", pady=5)
            tk.Entry(pad, textvariable=v_gem, show="•", font=("Segoe UI", 9), relief="solid", bd=1).grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=5)

            tk.Checkbutton(
                pad, text="Mostrar navegador durante a digitação", variable=v_nav, bg="#FFFFFF", font=("Segoe UI", 9)
            ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 12))

            btns = tk.Frame(pad, bg="#FFFFFF")
            btns.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))

            def _salvar():
                lim = v_lim.get().strip()
                if lim and (not lim.isdigit() or int(lim) <= 0):
                    messagebox.showwarning("Limite inválido", "Informe um número inteiro positivo ou deixe vazio.", parent=win)
                    return
                self.cfg = {
                    "godata_user": v_user.get().strip(),
                    "godata_pass": v_pass.get().strip(),
                    "mostrar_navegador": bool(v_nav.get()),
                    "limite_casos": lim,
                    "gemini_api_key": v_gem.get().strip(),
                }
                salvar_config(self.cfg)
                self._escrever_log("[OK] Configurações salvas.\n", "ok")
                win.destroy()

            def _atualizar_listas():
                _salvar()
                self.atualizar_listas_godata()

            tk.Button(
                btns, text="Salvar", command=_salvar, bg="#1B6EC2", fg="#FFFFFF",
                font=("Segoe UI", 9, "bold"), relief="flat", padx=16, pady=6, cursor="hand2"
            ).pack(side="right")
            tk.Button(
                btns, text="Atualizar Listas Go.Data", command=_atualizar_listas, bg="#EDF2F7", fg="#1B2A41",
                font=("Segoe UI", 9), relief="flat", padx=12, pady=6, cursor="hand2"
            ).pack(side="left")

        # --- LOG E CONTROLE ---
        def _verificar_inicial(self):
            if not os.path.exists(ARQUIVO_CREDENCIAIS):
                self._escrever_log(
                    f"[ALERTA] 'credenciais.json' não encontrado em {BASE_DIR}.\n", "erro"
                )
            else:
                self._escrever_log("Pronto para uso. Atualizando contadores da planilha...\n", "titulo")

        def _escrever_log(self, texto: str, tag: str | None = None):
            self.txt_log.configure(state="normal")
            if tag is None:
                low = texto.lower()
                if "[ok]" in low:
                    tag = "ok"
                elif "[alerta" in low or "[erro" in low or "traceback" in low or "pendência" in low:
                    tag = "erro"
                elif "[aviso" in low or "atenção" in low:
                    tag = "aviso"
                elif texto.strip().startswith(("===", ">>>")):
                    tag = "titulo"
            if tag:
                self.txt_log.insert("end", texto, tag)
            else:
                self.txt_log.insert("end", texto)
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        def _limpar_log(self):
            self.txt_log.configure(state="normal")
            self.txt_log.delete("1.0", "end")
            self.txt_log.configure(state="disabled")

        def _copiar_log(self):
            txt = self.txt_log.get("1.0", "end").strip()
            self.root.clipboard_clear()
            self.root.clipboard_append(txt)
            self._escrever_log("[OK] Log copiado.\n", "ok")

        def _set_ocupado(self, ocupado: bool, texto_status: str = ""):
            self.tarefa_em_andamento = ocupado
            estado = "disabled" if ocupado else "normal"
            for b in self.botoes_acao:
                b.configure(state=estado)
            self.btn_refresh.configure(state=estado)
            self.btn_parar.configure(state="normal" if ocupado else "disabled")
            if ocupado:
                self.progress.start(12)
                self.lbl_status.configure(text=f"● {texto_status}", fg="#1B6EC2")
            else:
                self.progress.stop()
                self.lbl_status.configure(text=f"● {texto_status or 'Pronto'}", fg="#1E7E34")

        def _cmd_worker(self, acao: str) -> list[str]:
            if getattr(sys, "frozen", False):
                return [sys.executable, "--worker", acao]
            return [sys.executable, os.path.abspath(__file__), "--worker", acao]

        def _rodar(self, titulo: str, acao: str, env_extra: dict[str, str] | None = None, silencioso: bool = False, refresh: bool = True):
            if self.tarefa_em_andamento:
                return
            if not os.path.exists(ARQUIVO_CREDENCIAIS):
                messagebox.showerror("Credenciais ausentes", f"Coloque 'credenciais.json' em:\n{BASE_DIR}")
                return

            self._set_ocupado(True, titulo)
            if not silencioso:
                self._escrever_log(f"\n=== {titulo} ({datetime.now().strftime('%H:%M:%S')}) ===\n", "titulo")

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            env["GODATA_USER"] = self.cfg.get("godata_user", "")
            env["GODATA_PASS"] = self.cfg.get("godata_pass", "")
            if self.cfg.get("gemini_api_key"):
                env["GEMINI_API_KEY"] = self.cfg["gemini_api_key"]
            if env_extra:
                env.update(env_extra)

            cmd = self._cmd_worker(acao)

            def _worker_thread():
                rc = -1
                try:
                    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    self.proc_atual = subprocess.Popen(
                        cmd,
                        cwd=BASE_DIR,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=env,
                        creationflags=flags,
                    )
                    assert self.proc_atual.stdout is not None
                    for ln in self.proc_atual.stdout:
                        if ln.startswith("CONTADORES_JSON:"):
                            try:
                                self.fila_log.put(("CONTADORES", json.loads(ln.split("CONTADORES_JSON:", 1)[1].strip())))
                            except Exception:
                                pass
                        elif not silencioso:
                            self.fila_log.put(("LOG", ln))
                    rc = self.proc_atual.wait()
                except Exception as exc:
                    self.fila_log.put(("LOG", f"[ERRO] {exc}\n"))
                finally:
                    self.proc_atual = None
                    self.fila_log.put(("FIM", (titulo, rc, silencioso, refresh)))

            threading.Thread(target=_worker_thread, daemon=True).start()

        def _processar_fila_log(self):
            try:
                while True:
                    tipo, payload = self.fila_log.get_nowait()
                    if tipo == "LOG":
                        self._escrever_log(payload)
                    elif tipo == "CONTADORES":
                        self._aplicar_contadores(payload)
                    elif tipo == "FIM":
                        titulo, rc, silencioso, refresh = payload
                        self._set_ocupado(False, "Pronto" if rc == 0 else "Interrompido/Aviso")
                        if not silencioso:
                            if rc == 0:
                                self._escrever_log(f"[OK] {titulo} concluído.\n", "ok")
                            else:
                                self._escrever_log(f"[AVISO] {titulo} encerrado (código {rc}).\n", "aviso")
                        if refresh:
                            self.root.after(200, self.atualizar_contadores)
            except queue.Empty:
                pass
            self.root.after(100, self._processar_fila_log)

        def _aplicar_contadores(self, dados: dict):
            self.contadores = dados
            self.kpi_novos.configure(text=str(dados.get("novos_orig", 0)))
            self.kpi_prontos.configure(text=str(dados.get("prontos_godata", 0)))
            self.kpi_inseridos.configure(text=str(dados.get("inseridos", 0)))
            self.lbl_hora.configure(text=f"Atualizado às {dados.get('atualizado_em', '')}")

        # --- AÇÕES ---
        def atualizar_contadores(self):
            self._rodar("Atualizando...", "contadores", silencioso=True, refresh=False)

        def simular_triagem(self):
            self._rodar("Simulação de Triagem e Anexos", "triagem_dry", refresh=False)

        def executar_triagem(self):
            novos = self.contadores.get("novos_orig")
            msg = (
                f"Conferir anexos e codificar {novos} caso(s) novo(s) da aba ORIGINAL para a aba CODIFICADO?"
                if novos is not None
                else "Conferir anexos e codificar novos casos da aba ORIGINAL para a aba CODIFICADO?"
            )
            if not messagebox.askyesno("Etapa 1 — Triagem", msg):
                return
            self._rodar("Triagem, Anexos e Codificação", "triagem", refresh=True)

        def atualizar_listas_godata(self):
            self._rodar("Atualizando Listas do Go.Data", "atualizar_godata", refresh=False)

        def executar_digitacao(self):
            prontos = self.contadores.get("prontos_godata")
            lim = str(self.cfg.get("limite_casos", "")).strip()
            qtd = f"{lim} (limite)" if lim else (str(prontos) if prontos is not None else "todos os")
            if not messagebox.askyesno(
                "Etapa 2 — Enviar para o Go.Data",
                f"Enviar {qtd} caso(s) aprovado(s) para o Go.Data?\n\n"
                "Lembrete: não acesse o Go.Data com o mesmo login durante a digitação.",
            ):
                return
            env_extra = {
                "GODATA_HEADLESS": "0" if self.cfg.get("mostrar_navegador") else "1",
                "GODATA_LIMITE_LINHAS": lim,
            }
            self._rodar("Digitação no Go.Data", "digitar", env_extra=env_extra, refresh=True)

        def executar_preencher_ids(self):
            self._rodar("Preenchendo IDs Faltantes", "preencher_ids", refresh=True)

        def executar_atualizar_oficial(self):
            if not messagebox.askyesno(
                "Atualizar Planilha Oficial 2026",
                "Repassar os casos e avaliações da aba CODIFICADO para a planilha oficial 'RIE - 2026 (respostas) USAR ESSA'\n"
                "(abas 'Respostas 2026' e 'Inseridos no SIALE': Atendido/Negado/Pendente + Data de avaliação)?",
            ):
                return
            self._rodar("Atualizar Planilha Oficial 2026", "atualizar_oficial", refresh=False)

        def executar_conferir_avaliacoes(self):
            if not messagebox.askyesno(
                "Conferir Avaliações no Go.Data",
                "Consultar as avaliações no Go.Data, atualizar a aba CODIFICADO e repassar os casos\n"
                "Aprazados e Negados para a aba 'acompanhamento' (ao lado da CODIFICADO)?",
            ):
                return
            self._rodar("Conferir Avaliações no Go.Data", "conferir_avaliacoes", refresh=False)

        def interromper_execucao(self):
            if not self.proc_atual:
                return
            if not messagebox.askyesno("Parar Execução", "Interromper a tarefa em andamento agora?"):
                return
            self._matar_proc()
            self._escrever_log("\n[AVISO] Interrompido pelo usuário.\n", "aviso")

        def _matar_proc(self):
            proc = self.proc_atual
            if not proc:
                return
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                else:
                    proc.terminate()
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        def abrir_ultimo_log(self):
            if os.path.exists(ARQUIVO_ULTIMO_LOG):
                os.startfile(ARQUIVO_ULTIMO_LOG)
            else:
                messagebox.showinfo("Log", "Ainda não há arquivo 'ultimo_log.txt'.")

        def abrir_pasta_logs(self):
            os.makedirs(PASTA_LOGS, exist_ok=True)
            os.startfile(PASTA_LOGS)

        def _ao_fechar(self):
            if self.proc_atual:
                if not messagebox.askyesno("Fechar", "Há uma tarefa rodando. Parar e fechar?"):
                    return
                self._matar_proc()
            self.root.destroy()

    root = tk.Tk()
    PainelCRIEApp(root)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--worker":
        sys.exit(_executar_modo_worker(sys.argv[2:]))
    iniciar_interface()
