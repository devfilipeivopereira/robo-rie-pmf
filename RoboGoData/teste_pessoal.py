from datetime import datetime
import json
import io
import os
import re
import sys
import traceback
import unicodedata
import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from env_loader import carregar_env

carregar_env()

NOME_PLANILHA_DRIVE = os.environ.get("GOOGLE_SHEET_NAME", "RIE 2027").strip()
COL_STATUS_ROBO = "STATUS ROBÔ"
URL_GODATA = os.environ.get("GODATA_LOGIN_URL", "https://godata.saude.sc.gov.br/auth/login").strip()
PASTA_ANEXOS = "anexos_temp"
ARQUIVO_CACHE_ANEXOS = os.path.join(PASTA_ANEXOS, "cache_anexos.json")
PASTA_LOGS = "logs"
ARQUIVO_LOG = "ultimo_log.txt"
ARQUIVO_PROCESSADOS = "linhas_processadas.json"

GODATA_USER = os.environ.get("GODATA_USER", "").strip()
GODATA_PASS = os.environ.get("GODATA_PASS", "").strip()

PROCESSAR_APENAS_PRIMEIRA_LINHA = False
LIMITE_LINHAS_POR_EXECUCAO: int | None = None
MARCAR_LINHA_COMO_PROCESSADA = True
SALVAR_CASO_AO_FINAL = True
INTERVALO_ENTRE_LINHAS_MS = 400
ATRASO_DIGITACAO_MS = 20

BAIXAR_ANEXOS_DRIVE = True
FORCAR_REDOWNLOAD_ANEXOS = False
TIMEOUT_GOTO_MS = 90000

COL_NOME = "Nome do paciente"
COL_MAE = "Nome da mãe"
COL_SEXO = "Sexo"
COL_BAIRRO = "Bairro"
COL_ENDERECO = "Endereço completo"
COL_NASCIMENTO = "Data de nascimento"
COL_UNIDADE = "CS responsável pela solicitação"
COL_PRESCRICAO = "Anexar a prescrição médica\n"
COL_CADERNETA = "Caderneta de vacina"
COL_INDICACAO = "Indicação clínica"
COL_VACINA = "Imunobiológicos solicitados"

FIXO_LOCAL = "florianópolis"
FIXO_CLASSIFICACAO = "AGUARDANDO ANÁLISE"
FIXO_SITUACAO = "não se aplica"
FIXO_CPF = "00000000000"
FIXO_REGIONAL = "Regional Grande Florianópolis"
FIXO_MUNICIPIO = "420540 Florianópolis"
FIXO_ENVIO_US = "sim"
FIXO_FORA_LISTA = "não"
FIXO_TECNICO_REGIONAL = "não"


class TeeLogger:
    """Duplica stdout/stderr no terminal e nos arquivos de log."""

    def __init__(self, caminho_arquivo: str, caminho_historico: str | None = None):
        self._stdout_original = sys.stdout
        self._stderr_original = sys.stderr
        self._arquivo = open(caminho_arquivo, "w", encoding="utf-8")
        self._historico = open(caminho_historico, "w", encoding="utf-8") if caminho_historico else None

    def write(self, mensagem: str):
        self._stdout_original.write(mensagem)
        self._arquivo.write(mensagem)
        self._arquivo.flush()
        if self._historico:
            self._historico.write(mensagem)
            self._historico.flush()

    def flush(self):
        self._stdout_original.flush()
        self._arquivo.flush()
        if self._historico:
            self._historico.flush()

    def fechar(self):
        sys.stdout = self._stdout_original
        sys.stderr = self._stderr_original
        self._arquivo.close()
        if self._historico:
            self._historico.close()


def normalizar_texto(texto: str) -> str:
    if not texto:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(ch for ch in sem_acento if not unicodedata.combining(ch))
    sem_prefixo = re.sub(r"^\(\d+\)\s*", "", sem_acento)
    return " ".join(sem_prefixo.lower().split()).strip()


def dividir_valores_planilha(valor: object) -> list[str]:
    if not valor:
        return []
    partes = re.split(r"[,;\n|]+", str(valor))
    limpos = [" ".join(p.split()).strip() for p in partes if " ".join(p.split()).strip()]
    return limpos or [str(valor).strip()]


def parsear_data_flexivel(valor: object) -> datetime | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor
    txt = str(valor).strip()
    if not txt:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(txt[:10], fmt)
        except Exception:
            continue
    return None


def obter_valor_coluna(dados: dict, nome_esperado: str) -> str:
    if nome_esperado in dados:
        return str(dados.get(nome_esperado) or "").strip()
    alvo_norm = normalizar_texto(nome_esperado)
    for k, v in dados.items():
        if normalizar_texto(k) == alvo_norm:
            return str(v or "").strip()
    return ""


def obter_email_conta_servico() -> str:
    try:
        with open("credenciais.json", "r", encoding="utf-8") as f:
            return json.load(f).get("client_email", "(não encontrado)")
    except Exception:
        return "(não foi possível ler credenciais.json)"


def obter_credenciais():
    escopos = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    return Credentials.from_service_account_file("credenciais.json", scopes=escopos)


def abrir_aba_planilha(credenciais):
    cliente = gspread.authorize(credenciais)
    return cliente.open(NOME_PLANILHA_DRIVE).sheet1


def ler_linhas_planilha_aba(aba) -> list[tuple[int, dict]]:
    linhas = aba.get_all_records()
    if not linhas:
        raise ValueError("A planilha não possui linhas de dados.")
    return [(idx + 2, linha) for idx, linha in enumerate(linhas)]


def _obter_valor_status_linha(dados: dict) -> str:
    return obter_valor_coluna(dados, COL_STATUS_ROBO)


def linha_precisa_rodar_status(dados: dict) -> bool:
    status_norm = normalizar_texto(_obter_valor_status_linha(dados))
    if not status_norm:
        return True
    if "nao inserido" in status_norm:
        return True
    if status_norm.startswith(("inserido no go.data", "inserido no godata", "inserido")):
        return False
    return False


def _obter_ou_criar_coluna_status(aba, nome_coluna: str = COL_STATUS_ROBO) -> int:
    cabecalhos = aba.row_values(1)
    alvo_norm = normalizar_texto(nome_coluna)
    for idx, col in enumerate(cabecalhos, start=1):
        if normalizar_texto(col) == alvo_norm:
            return idx
    nova_col = len(cabecalhos) + 1
    aba.update_cell(1, nova_col, nome_coluna)
    print(f"  [OK] Coluna '{nome_coluna}' criada na coluna {nova_col}.")
    return nova_col


def registrar_status_planilha(aba, num_linha: int, status_texto: str):
    if aba is None:
        return
    try:
        col_idx = _obter_ou_criar_coluna_status(aba, COL_STATUS_ROBO)
        valor_limpo = " ".join(str(status_texto).split()).strip()[:300]
        aba.update_cell(num_linha, col_idx, valor_limpo)
        print(f"  [OK] Planilha linha {num_linha} -> '{COL_STATUS_ROBO}' = '{valor_limpo}'")
    except Exception as e:
        print(f"  [AVISO] Não foi possível atualizar '{COL_STATUS_ROBO}' na linha {num_linha}: {e}")


def carregar_processados() -> set[str]:
    if not os.path.exists(ARQUIVO_PROCESSADOS):
        return set()
    try:
        with open(ARQUIVO_PROCESSADOS, "r", encoding="utf-8") as f:
            return set(json.load(f).get("chaves", []))
    except Exception:
        return set()


def registrar_processado(chave: str):
    chaves = carregar_processados()
    chaves.add(chave)
    with open(ARQUIVO_PROCESSADOS, "w", encoding="utf-8") as f:
        json.dump(
            {
                "atualizado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "chaves": sorted(chaves),
            },
            f,
            ensure_ascii=False,
            indent=2,
        )


def montar_chave_linha(num_linha: int, dados: dict) -> str:
    nome = normalizar_texto(obter_valor_coluna(dados, COL_NOME))
    nasc = obter_valor_coluna(dados, COL_NASCIMENTO)
    return f"L{num_linha}:{nome}:{nasc}"


def linha_tem_dados_minimos(dados: dict) -> bool:
    return bool(obter_valor_coluna(dados, COL_NOME))


def extrair_id_drive(link_ou_texto: str) -> str | None:
    if not link_ou_texto:
        return None
    for padrao in [
        r"/file/d/([a-zA-Z0-9_-]+)",
        r"[?&]id=([a-zA-Z0-9_-]+)",
        r"/d/([a-zA-Z0-9_-]+)",
    ]:
        m = re.search(padrao, str(link_ou_texto).strip())
        if m:
            return m.group(1)
    return None


def _carregar_cache_anexos() -> dict[str, str]:
    if not os.path.exists(ARQUIVO_CACHE_ANEXOS):
        return {}
    try:
        with open(ARQUIVO_CACHE_ANEXOS, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _salvar_cache_anexos(cache: dict[str, str]):
    os.makedirs(PASTA_ANEXOS, exist_ok=True)
    with open(ARQUIVO_CACHE_ANEXOS, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _buscar_anexo_em_cache(prefixo: str, file_id: str) -> str | None:
    cache = _carregar_cache_anexos()
    caminho = cache.get(f"{prefixo}:{file_id}")
    if caminho and os.path.isfile(caminho) and os.path.getsize(caminho) > 0:
        return caminho
    if os.path.isdir(PASTA_ANEXOS):
        chave_prefixo = f"{prefixo}_{file_id[:8]}_"
        for nome in os.listdir(PASTA_ANEXOS):
            if nome.startswith(chave_prefixo):
                cand = os.path.join(PASTA_ANEXOS, nome)
                if os.path.isfile(cand) and os.path.getsize(cand) > 0:
                    return cand
    return None


def baixar_anexo_drive(servico_drive, valor_coluna: str, prefixo: str) -> str | None:
    if not valor_coluna or str(valor_coluna).strip() == "":
        print(f"  [AVISO] Sem link para '{prefixo}'.")
        return None
    file_id = extrair_id_drive(valor_coluna)
    if not file_id:
        print(f"  [AVISO] Link sem ID válido para '{prefixo}'.")
        return None

    if not FORCAR_REDOWNLOAD_ANEXOS:
        existente = _buscar_anexo_em_cache(prefixo, file_id)
        if existente:
            print(f"  [OK] Anexo ({prefixo}) reaproveitado: {existente}")
            return existente

    os.makedirs(PASTA_ANEXOS, exist_ok=True)
    try:
        meta = (
            servico_drive.files()
            .get(fileId=file_id, fields="name, mimeType", supportsAllDrives=True)
            .execute()
        )
        nome_limpo = re.sub(r'[\\/:*?"<>|]+', "_", meta.get("name") or f"{prefixo}_arquivo")
        destino = os.path.join(PASTA_ANEXOS, f"{prefixo}_{file_id[:8]}_{nome_limpo}")
        eh_google_doc = meta.get("mimeType", "").startswith("application/vnd.google-apps.")
        if eh_google_doc and not destino.lower().endswith(".pdf"):
            destino += ".pdf"

        if os.path.exists(destino) and os.path.getsize(destino) > 0 and not FORCAR_REDOWNLOAD_ANEXOS:
            cache = _carregar_cache_anexos()
            cache[f"{prefixo}:{file_id}"] = destino
            _salvar_cache_anexos(cache)
            print(f"  [OK] Anexo ({prefixo}) reaproveitado: {destino}")
            return destino

        if eh_google_doc:
            request = servico_drive.files().export_media(fileId=file_id, mimeType="application/pdf")
        else:
            request = servico_drive.files().get_media(fileId=file_id, supportsAllDrives=True)

        with io.FileIO(destino, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

        cache = _carregar_cache_anexos()
        cache[f"{prefixo}:{file_id}"] = destino
        _salvar_cache_anexos(cache)
        print(f"  [OK] Anexo ({prefixo}): {destino}")
        return destino
    except Exception as e:
        print(f"  [ERRO] Anexo '{prefixo}': {e}")
        print(f"  [DICA] Compartilhe com: {obter_email_conta_servico()}")
        return None


def salvar_print_seguro(pagina, nome_arquivo: str = "erro_tela.png"):
    try:
        if not pagina.is_closed():
            pagina.screenshot(path=nome_arquivo)
            print(f"  [OK] Print salvo em '{nome_arquivo}'.")
    except Exception:
        pass


def obter_resumo_erros_tela(pagina) -> str:
    try:
        if pagina.is_closed():
            return "Página fechada"
        try:
            banner = pagina.locator("text=/error\\(s\\)|erro\\(s\\)|click here to see details/i").first
            if banner.count() > 0 and banner.is_visible():
                banner.click(timeout=1500)
                pagina.wait_for_timeout(300)
        except Exception:
            pass
        erros_form = pagina.evaluate(
            """() => {
                const visivel = (el) => {
                    const r = el.getBoundingClientRect();
                    const st = window.getComputedStyle(el);
                    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
                };
                const msgs = Array.from(document.querySelectorAll('mat-error, .mat-error, .error, [role="alert"], .snack-bar-container, .mat-snack-bar-container, .alert, .alert-danger, mat-dialog-container'))
                    .filter(visivel)
                    .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
                    .filter(Boolean);
                const invalidos = Array.from(document.querySelectorAll('input.ng-invalid, textarea.ng-invalid, mat-select.ng-invalid, select.ng-invalid'))
                    .filter(visivel)
                    .map(el => el.getAttribute('name') || el.getAttribute('aria-label') || el.id || el.tagName.toLowerCase());
                return { msgs: msgs.slice(0, 6), invalidos: invalidos.slice(0, 6) };
            }"""
        )
        partes = []
        if erros_form.get("msgs"):
            partes.append(", ".join(dict.fromkeys(erros_form["msgs"])))
        if erros_form.get("invalidos"):
            partes.append("campos inválidos: " + ", ".join(dict.fromkeys(erros_form["invalidos"])))
        return " | ".join(partes) if partes else "Falha ao confirmar criação no Go.Data"
    except Exception:
        return "Falha ao confirmar criação no Go.Data"


def limpar_overlay_se_houver(pagina):
    try:
        if pagina.is_closed():
            return
        for _ in range(4):
            backdrop = pagina.locator(".cdk-overlay-backdrop").first
            if backdrop.count() > 0 and backdrop.is_visible():
                pagina.keyboard.press("Escape")
                pagina.wait_for_timeout(120)
                if backdrop.count() > 0 and backdrop.is_visible():
                    try:
                        backdrop.click(force=True, timeout=800)
                        pagina.wait_for_timeout(120)
                    except Exception:
                        pass
            else:
                break
    except Exception:
        pass


def _fazer_login_se_necessario(pagina, timeout_pass_ms: int = 10000) -> bool:
    if not (GODATA_USER and GODATA_PASS):
        return False
    try:
        campo_pass = pagina.locator("input[type='password']").first
        campo_user = pagina.locator(
            "input[type='email'], input[name*='user' i], input[name*='email' i], input[type='text']"
        ).first
        if campo_pass.is_visible(timeout=timeout_pass_ms) and campo_user.is_visible(timeout=5000):
            campo_user.fill(GODATA_USER)
            campo_pass.fill(GODATA_PASS)
            btn_login = pagina.locator(
                "button[type='submit'], button:has-text('Login'), button:has-text('Entrar'), button:has-text('Sign in')"
            ).first
            if btn_login.is_visible(timeout=3000):
                btn_login.click()
                print("  [OK] Login automático enviado; aguardando carregar...")
                if not pagina.is_closed():
                    try:
                        campo_pass.wait_for(state="hidden", timeout=12000)
                    except Exception:
                        pagina.wait_for_timeout(4000)
                    pagina.wait_for_timeout(1200)
                return True
    except Exception as e:
        print(f"  [AVISO] Login automático não disparou: {e}")
    return False


def abrir_godata_e_logar(pagina, url: str):
    print(f"\nAbrindo {url} (limite de {TIMEOUT_GOTO_MS // 1000}s)...")
    try:
        pagina.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_GOTO_MS)
        pagina.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeoutError:
        pass
    except Exception:
        pass

    if pagina.is_closed():
        raise RuntimeError("Página fechada durante o carregamento inicial.")

    _fazer_login_se_necessario(pagina, timeout_pass_ms=10000)


def _clicar_botao_adicionar_caso(pagina) -> bool:
    candidatos = [
        pagina.get_by_role("button", name=re.compile(r"^\s*(add|adicionar)\s*$", re.I)),
        pagina.locator(
            "button[mattooltip*='Add' i], button[mattooltip*='Adicionar' i], "
            "button[aria-label*='Add' i], button[aria-label*='Adicionar' i], "
            "button[aria-label*='Create' i], button[aria-label*='Novo' i], "
            "a[mattooltip*='Add' i], a[mattooltip*='Adicionar' i]"
        ),
        pagina.locator("button, a").filter(has_text=re.compile(r"\b(add|adicionar|novo caso|add case)\b", re.I)),
        pagina.locator("button:has(mat-icon), a:has(mat-icon)").filter(has_text=re.compile(r"add|person_add|\+", re.I)),
        pagina.locator("button[class*='fab' i], a[class*='fab' i]"),
    ]
    for loc in candidatos:
        try:
            for i in range(loc.count()):
                btn = loc.nth(i)
                if btn.is_visible():
                    btn.scroll_into_view_if_needed(timeout=1500)
                    btn.click(timeout=4000)
                    return True
        except Exception:
            continue
    return False


def ir_para_adicionar_caso(pagina) -> bool:
    try:
        limpar_overlay_se_houver(pagina)
        if "/auth/login" in (pagina.url or "").lower():
            print("  [INFO] Sessão do Go.Data voltou para o login; refazendo login automático...")
            _fazer_login_se_necessario(pagina, timeout_pass_ms=5000)
        else:
            _fazer_login_se_necessario(pagina, timeout_pass_ms=800)

        campo_nome = pagina.locator("input[name='firstName']").first
        if campo_nome.count() > 0:
            try:
                if campo_nome.is_visible(timeout=1000) and not (campo_nome.input_value() or "").strip():
                    return True
            except Exception:
                pass

        pagina.wait_for_timeout(600)

        url_atual = (pagina.url or "").lower()
        na_lista_casos = bool(re.search(r"/cases/?(\?.*)?$", url_atual))
        if not na_lista_casos:
            candidatos_menu = [
                pagina.locator("a[href='/cases'], a[href*='/cases']").first,
                pagina.locator("mat-nav-list a, nav a, aside a, .sidenav a, .sidebar a").filter(
                    has_text=re.compile(r"case|caso|cases|casos", re.I)
                ).first,
                pagina.locator("aside button, nav button, .sidenav button, .sidebar button").nth(1),
            ]
            for loc in candidatos_menu:
                try:
                    if loc.count() > 0 and loc.is_visible(timeout=1500):
                        loc.click(timeout=4000)
                        pagina.wait_for_timeout(1000)
                        break
                except Exception:
                    continue

            if not re.search(r"/cases/?(\?.*)?$", (pagina.url or "").lower()):
                try:
                    pagina.goto("https://godata.saude.sc.gov.br/cases", wait_until="domcontentloaded", timeout=30000)
                    pagina.wait_for_timeout(1200)
                except Exception:
                    pass
                if "/auth/login" in (pagina.url or "").lower():
                    print("  [INFO] Sessão expirou ao abrir /cases; refazendo login...")
                    _fazer_login_se_necessario(pagina, timeout_pass_ms=5000)
                    pagina.goto("https://godata.saude.sc.gov.br/cases", wait_until="domcontentloaded", timeout=30000)
                    pagina.wait_for_timeout(1200)

        for _tent in range(15):
            if _clicar_botao_adicionar_caso(pagina):
                break
            seletores_add = [
                pagina.locator("a[href*='/cases/create'], a[href*='/cases/add']").first,
                pagina.get_by_role("button", name=re.compile(r"add case|adicionar caso|novo caso|adicionar|add|create|novo", re.I)).first,
                pagina.get_by_role("link", name=re.compile(r"add case|adicionar caso|novo caso|adicionar|add|create", re.I)).first,
                pagina.locator("button[aria-label*='add' i]").first,
            ]
            clicou_add = False
            for loc in seletores_add:
                try:
                    if loc.count() > 0 and loc.is_visible(timeout=500):
                        loc.scroll_into_view_if_needed(timeout=2500)
                        loc.click(timeout=5000)
                        clicou_add = True
                        break
                except Exception:
                    continue
            if clicou_add:
                break
            pagina.wait_for_timeout(600)

        pagina.locator("input[name='firstName']").first.wait_for(state="visible", timeout=20000)
        return True
    except Exception as e:
        print(f"  [AVISO] Não foi possível abrir o formulário de novo caso: {e}")
        return False


def _indice_etapa_ativa(pagina) -> tuple[int, str]:
    try:
        res = pagina.evaluate(
            """() => {
                const headers = Array.from(document.querySelectorAll('.mat-step-header'));
                for (let i = 0; i < headers.length; i++) {
                    if (headers[i].getAttribute('aria-selected') === 'true') {
                        return [i, (headers[i].innerText || '').replace(/\\s+/g, ' ').trim()];
                    }
                }
                return [-1, ''];
            }"""
        )
        return int(res[0]), str(res[1])
    except Exception:
        return -1, ""


def _obter_container_etapa_ativa(pagina):
    idx, _ = _indice_etapa_ativa(pagina)
    paineis = pagina.locator(".mat-horizontal-stepper-content")
    if idx >= 0 and paineis.count() > idx:
        return paineis.nth(idx)
    return pagina


def clicar_proximo_e_confirmar(pagina, texto_esperado_prox_aba: str, destino_log: str) -> tuple[bool, str]:
    try:
        limpar_overlay_se_houver(pagina)
        idx_antes, _ = _indice_etapa_ativa(pagina)
        alvo_norm = normalizar_texto(texto_esperado_prox_aba)
        container = _obter_container_etapa_ativa(pagina)

        btn_prox = container.get_by_role("button", name=re.compile(r"próximo|proximo|next", re.I)).first
        if btn_prox.count() == 0 or not btn_prox.is_visible():
            btn_prox = pagina.get_by_role("button", name=re.compile(r"próximo|proximo|next", re.I)).first

        btn_prox.scroll_into_view_if_needed(timeout=2500)
        btn_prox.click(timeout=5000)

        for _ in range(25):
            pagina.wait_for_timeout(200)
            idx_depois, nome_depois = _indice_etapa_ativa(pagina)
            nome_norm = normalizar_texto(nome_depois)
            if (alvo_norm and alvo_norm in nome_norm) or (idx_antes >= 0 and idx_depois > idx_antes):
                pagina.wait_for_timeout(300)
                print(f"\n  [OK] Avançou para '{destino_log}' (etapa ativa: '{nome_depois}').")
                return True, ""

        resumo = obter_resumo_erros_tela(pagina)
        print(f"\n  [ERRO] Não avançou para '{destino_log}': {resumo}")
        return False, f"Travou antes de '{destino_log}': {resumo}"
    except Exception as e:
        print(f"\n  [ERRO] Próximo ({destino_log}): {e}")
        return False, f"Erro ao avançar para '{destino_log}': {e}"


def preencher_por_name(pagina, nome_campo: str, valor: object, rotulo_log: str):
    try:
        txt = "" if valor is None else str(valor).strip()
        if not txt:
            print(f"  [AVISO] {rotulo_log}: valor vazio na planilha.")
            return
        campo = pagina.locator(f"input[name='{nome_campo}'], textarea[name='{nome_campo}']").first
        campo.wait_for(state="visible", timeout=8000)
        campo.scroll_into_view_if_needed(timeout=2500)
        campo.click(timeout=3000)
        campo.fill(txt)
        pagina.keyboard.press("Tab")
        print(f"  [OK] {rotulo_log} <- '{txt}'")
    except Exception as e:
        print(f"  [AVISO] Erro ao preencher {rotulo_log}: {e}")


def _campo_data_esta_invalido(campo) -> bool:
    try:
        return bool(
            campo.evaluate(
                """el => {
                    const cls = el.className || '';
                    if (cls.includes('ng-invalid')) return true;
                    const mf = el.closest('mat-form-field');
                    if (!mf) return false;
                    if ((mf.className || '').includes('mat-form-field-invalid')) return true;
                    return !!mf.querySelector('mat-error, .mat-error');
                }"""
            )
        )
    except Exception:
        return False


def _preencher_data_inteligente(pagina, campo, dt: datetime, rotulo_log: str) -> bool:
    candidatos = [dt.strftime("%Y-%m-%d"), dt.strftime("%d/%m/%Y"), dt.strftime("%m/%d/%Y")]
    for formato_valor in dict.fromkeys(candidatos):
        try:
            limpar_overlay_se_houver(pagina)
            campo.scroll_into_view_if_needed(timeout=2500)
            campo.click(timeout=3000)
            campo.fill("")
            campo.fill(formato_valor)
            pagina.keyboard.press("Tab")
            pagina.wait_for_timeout(180)
            limpar_overlay_se_houver(pagina)
            if not _campo_data_esta_invalido(campo):
                print(f"  [OK] {rotulo_log} <- '{formato_valor}'")
                return True
        except Exception:
            continue
    limpar_overlay_se_houver(pagina)
    print(f"  [AVISO] {rotulo_log}: nenhum formato de data validou (último valor testado: '{candidatos[-1]}').")
    return False


def preencher_data_hoje_por_rotulo(pagina, rotulo_campo: str, rotulo_log: str):
    try:
        container = _obter_container_etapa_ativa(pagina)
        campo = container.locator("mat-form-field").filter(
            has=container.locator("label, mat-label").filter(has_text=re.compile(re.escape(rotulo_campo), re.I))
        ).locator("input").first
        if campo.count() == 0:
            campo = container.get_by_label(re.compile(re.escape(rotulo_campo), re.I)).first
        _preencher_data_inteligente(pagina, campo, datetime.now(), rotulo_log)
    except Exception as e:
        print(f"  [AVISO] Erro em {rotulo_log}: {e}")


def _coletar_opcoes_validas_overlay(pagina) -> list[tuple[object, str]]:
    opcoes_validas = []
    for op in pagina.locator(".cdk-overlay-pane mat-option, .cdk-overlay-pane .mat-option, .cdk-overlay-pane [role='option']").all():
        try:
            if not op.is_visible():
                continue
            disabled_attr = (op.get_attribute("aria-disabled") or "").lower()
            classe_attr = (op.get_attribute("class") or "").lower()
            if (
                disabled_attr == "true"
                or "mat-option-disabled" in classe_attr
                or "contains-mat-select-search" in classe_attr
            ):
                continue
            op_txt = " ".join((op.inner_text() or "").split()).strip()
            if op_txt:
                opcoes_validas.append((op, op_txt))
        except Exception:
            continue
    return opcoes_validas


def _tentar_filtrar_busca_overlay(pagina, termo: str) -> bool:
    try:
        campo_busca = pagina.locator(
            ".cdk-overlay-pane input[type='text'], .cdk-overlay-pane input:not([type='hidden']):not([type='checkbox'])"
        ).first
        if campo_busca.count() > 0 and campo_busca.is_visible():
            campo_busca.fill("")
            campo_busca.fill(termo)
            pagina.wait_for_timeout(300)
            return True
    except Exception:
        pass
    return False


def _encontrar_melhor_opcao(opcoes_validas: list[tuple[object, str]], alvo_raw: str) -> tuple[object, str] | None:
    alvo_norm = normalizar_texto(alvo_raw)
    if not alvo_norm:
        return None

    m_num = re.match(r"^\((\d+)\)", str(alvo_raw).strip())
    codigo_parenteses = f"({m_num.group(1)})" if m_num else ""

    for op, op_txt in opcoes_validas:
        if normalizar_texto(op_txt) == alvo_norm:
            return op, op_txt

    if codigo_parenteses:
        for op, op_txt in opcoes_validas:
            if op_txt.strip().startswith(codigo_parenteses):
                return op, op_txt

    for op, op_txt in opcoes_validas:
        op_norm = normalizar_texto(op_txt)
        if len(alvo_norm) >= 3 and (alvo_norm in op_norm or op_norm in alvo_norm):
            return op, op_txt

    # Fallback por código CNES ou tokens (ex: '4126416-ESPACO IMUNIZA FLORIPA' vs '4126416 - ESPAÇO IMUNIZA')
    tokens_alvo = [t for t in re.split(r"[\s\-_/]+", alvo_norm) if len(t) >= 3 and t not in {"dos", "das", "para", "com", "floripa", "espaco", "centro", "saude"}]
    cnes_tokens = [t for t in tokens_alvo if t.isdigit() and len(t) >= 5]
    if cnes_tokens:
        for op, op_txt in opcoes_validas:
            op_norm = normalizar_texto(op_txt)
            if any(c in op_norm for c in cnes_tokens):
                return op, op_txt
    if tokens_alvo:
        melhor = None
        melhor_score = 0
        minimo = min(2, len(tokens_alvo))
        for op, op_txt in opcoes_validas:
            op_norm = normalizar_texto(op_txt)
            score = sum(1 for t in tokens_alvo if t in op_norm)
            if score >= minimo and score > melhor_score:
                melhor = (op, op_txt)
                melhor_score = score
        if melhor:
            return melhor

    return None


def _listar_todas_opcoes_overlay(pagina) -> list[str]:
    todas: list[str] = []
    vistas: set[str] = set()
    try:
        # Encontra o elemento realmente rolável dentro de .cdk-overlay-pane
        for _ in range(30):
            for _, txt in _coletar_opcoes_validas_overlay(pagina):
                if txt not in vistas:
                    vistas.add(txt)
                    todas.append(txt)
            moveu = pagina.evaluate(
                """() => {
                    const pane = document.querySelector('.cdk-overlay-pane');
                    if (!pane) return false;
                    const cands = [pane, ...pane.querySelectorAll('*')];
                    for (const el of cands) {
                        if (el.scrollHeight > el.clientHeight + 4) {
                            const antes = el.scrollTop;
                            el.scrollTop = Math.min(el.scrollHeight, el.scrollTop + Math.max(200, el.clientHeight * 0.8));
                            if (el.scrollTop > antes) return true;
                        }
                    }
                    return false;
                }"""
            )
            if not moveu:
                break
            pagina.wait_for_timeout(150)
    except Exception:
        pass
    return todas


def _selecionar_valores_em_mat_select(
    pagina,
    gatilho,
    valores: list[str],
    rotulo_log: str,
    permitir_fallback_primeiro: bool = False,
) -> list[str]:
    selecionados: list[str] = []
    try:
        limpar_overlay_se_houver(pagina)
        gatilho.scroll_into_view_if_needed(timeout=2500)
        gatilho.click(timeout=4000)
        pagina.wait_for_timeout(350)

        eh_multi = (gatilho.get_attribute("aria-multiselectable") or "").lower() == "true"
        if not eh_multi:
            eh_multi = pagina.locator(".cdk-overlay-pane mat-pseudo-checkbox").count() > 0

        for idx_val, val in enumerate(valores):
            if idx_val > 0 and not eh_multi:
                break
            opcoes_validas = _coletar_opcoes_validas_overlay(pagina)
            escolhida = _encontrar_melhor_opcao(opcoes_validas, val)

            if escolhida is None:
                if _tentar_filtrar_busca_overlay(pagina, val):
                    opcoes_validas = _coletar_opcoes_validas_overlay(pagina)
                    escolhida = _encontrar_melhor_opcao(opcoes_validas, val)
                    if escolhida is None:
                        termos_alt = [
                            t for t in re.split(r"[\s\-_/]+", normalizar_texto(val))
                            if len(t) >= 4 and t not in {"espaco", "centro", "saude"}
                        ]
                        for termo_alt in termos_alt[:3]:
                            if _tentar_filtrar_busca_overlay(pagina, termo_alt):
                                opcoes_validas = _coletar_opcoes_validas_overlay(pagina)
                                escolhida = _encontrar_melhor_opcao(opcoes_validas, val)
                                if escolhida:
                                    break
                    if escolhida is None:
                        _tentar_filtrar_busca_overlay(pagina, "")
                        opcoes_validas = _coletar_opcoes_validas_overlay(pagina)
                else:
                    for _ in range(30):
                        moveu = pagina.evaluate(
                            """() => {
                                const pane = document.querySelector('.cdk-overlay-pane');
                                if (!pane) return false;
                                const cands = [pane, ...pane.querySelectorAll('*')];
                                for (const el of cands) {
                                    if (el.scrollHeight > el.clientHeight + 4) {
                                        const antes = el.scrollTop;
                                        el.scrollTop = Math.min(el.scrollHeight, el.scrollTop + Math.max(200, el.clientHeight * 0.8));
                                        if (el.scrollTop > antes) return true;
                                    }
                                }
                                return false;
                            }"""
                        )
                        if not moveu:
                            break
                        pagina.wait_for_timeout(150)
                        opcoes_validas = _coletar_opcoes_validas_overlay(pagina)
                        escolhida = _encontrar_melhor_opcao(opcoes_validas, val)
                        if escolhida:
                            break

            if escolhida is None and permitir_fallback_primeiro and opcoes_validas:
                for op, op_txt in opcoes_validas:
                    if normalizar_texto(op_txt) not in {"selecione", "select", ""}:
                        escolhida = (op, op_txt)
                        break

            if escolhida:
                op_el, op_txt = escolhida
                op_el.scroll_into_view_if_needed(timeout=2000)
                op_el.click(timeout=4000)
                pagina.wait_for_timeout(250)
                selecionados.append(op_txt)
            else:
                amostra = [t for _, t in opcoes_validas[:6]]
                print(f"  [AVISO] Opção '{val}' não encontrada em {rotulo_log}. Amostra: {amostra}")

        if eh_multi or pagina.locator(".cdk-overlay-backdrop").count() > 0:
            limpar_overlay_se_houver(pagina)

        if selecionados:
            resumo = selecionados[0] if len(selecionados) == 1 else str(selecionados)
            print(f"  [OK] {rotulo_log} <- '{resumo}'")
    except Exception as e:
        limpar_overlay_se_houver(pagina)
        print(f"  [AVISO] Erro em {rotulo_log}: {e}")
    return selecionados


def selecionar_dropdown_por_rotulo(pagina, rotulo_campo: str, valor: object, rotulo_log: str):
    txt = "" if valor is None else str(valor).strip()
    if not txt:
        print(f"  [AVISO] {rotulo_log}: valor vazio.")
        return
    container = _obter_container_etapa_ativa(pagina)
    gatilho = container.locator("mat-form-field").filter(
        has=container.locator("label, mat-label").filter(has_text=re.compile(re.escape(rotulo_campo), re.I))
    ).locator("mat-select, input").first
    if gatilho.count() == 0:
        gatilho = container.get_by_label(re.compile(re.escape(rotulo_campo), re.I)).first
    _selecionar_valores_em_mat_select(pagina, gatilho, [txt], rotulo_log)


def _preencher_data_nascimento_aba3(pagina, container, valor: object):
    dt = parsear_data_flexivel(valor)
    if not dt:
        print(f"  [AVISO] Data de nascimento do paciente: valor inválido '{valor}'.")
        return

    for inp in container.locator("input").all():
        try:
            if not inp.is_visible():
                continue
            ph = (inp.get_attribute("placeholder") or "").strip().lower()
            if "procurar" in ph or "search" in ph:
                continue
            info_inp = normalizar_texto(
                " ".join(
                    [
                        inp.get_attribute("name") or "",
                        inp.get_attribute("id") or "",
                        inp.get_attribute("aria-label") or "",
                        ph,
                    ]
                )
            )
            mf = inp.locator("xpath=ancestor::mat-form-field[1]")
            texto_mf = normalizar_texto(mf.inner_text() if mf.count() > 0 else "")
            tem_cal = (
                mf.locator("button[aria-label*='calendar' i], mat-datepicker-toggle").count() > 0
                if mf.count() > 0
                else False
            )
            if "nascimento" in info_inp or "birth" in info_inp or "nascimento" in texto_mf or "birth" in texto_mf or tem_cal:
                if _preencher_data_inteligente(pagina, inp, dt, "Data de nascimento do paciente"):
                    return
        except Exception:
            continue

    print("  [AVISO] Data de nascimento do paciente: campo de data visível não encontrado na Aba 3.")


def _preencher_cpf_aba3(pagina, container, valor: object, rotulo_log: str):
    try:
        limpar_overlay_se_houver(pagina)
        cpf_alvo = re.sub(r"\D+", "", str(valor or "")) or FIXO_CPF
        campo = container.locator("input[name*='cpf' i], textarea[name*='cpf' i]").first
        if campo.count() == 0:
            campo = pagina.locator("input[name*='cpf' i], textarea[name*='cpf' i]").first
        if campo.count() == 0:
            print(f"  [AVISO] {rotulo_log}: campo CPF não encontrado no DOM.")
            return

        if not campo.is_visible():
            for gat in container.locator("mat-expansion-panel-header, .mat-expansion-panel-header, [role='tab']").all():
                try:
                    if not gat.is_visible():
                        continue
                    t = normalizar_texto(gat.inner_text() or "")
                    if any(k in t for k in ("cpf", "identificacao", "paciente", "dados", "cadastro")):
                        gat.scroll_into_view_if_needed(timeout=1500)
                        gat.click(timeout=1500)
                        pagina.wait_for_timeout(200)
                        if campo.is_visible():
                            break
                except Exception:
                    continue

        if campo.is_visible():
            try:
                campo.scroll_into_view_if_needed(timeout=2000)
                campo.click(timeout=2500)
                campo.fill(cpf_alvo)
                pagina.keyboard.press("Tab")
                print(f"  [OK] {rotulo_log} <- '{cpf_alvo}'")
                return
            except Exception:
                limpar_overlay_se_houver(pagina)

        el_handle = campo.element_handle(timeout=1500)
        if el_handle:
            pagina.evaluate(
                """([el, val]) => {
                    if (!el) return;
                    el.focus();
                    el.value = val;
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: true }));
                }""",
                [el_handle, cpf_alvo],
            )
            print(f"  [OK] {rotulo_log} (DOM direto) <- '{cpf_alvo}'")
        else:
            print(f"  [AVISO] {rotulo_log}: não foi possível obter handle do campo.")
    except Exception as e:
        print(f"  [AVISO] Erro ao preencher {rotulo_log}: {e}")


def _obter_texto_pergunta_do_elemento(el) -> str:
    try:
        return str(
            el.evaluate(
                """el => {
                    const nameAttr = el.getAttribute('name') || '';
                    const aria = el.getAttribute('aria-label') || '';
                    let cur = el;
                    for (let i = 0; i < 15 && cur; i++) {
                        // Procura irmãos anteriores do bloco atual que contenham o enunciado da pergunta
                        let prev = cur.previousElementSibling;
                        for (let s = 0; s < 3 && prev; s++) {
                            const pt = (prev.innerText || '').replace(/\\s+/g, ' ').trim();
                            if (pt && !/^selecione (a resposta|respostas)\\s*\\*?$/i.test(pt) && !/^este campo [ée] obrigat[oó]rio$/i.test(pt)) {
                                return [pt.slice(0, 260), nameAttr, aria].filter(Boolean).join(' | ');
                            }
                            prev = prev.previousElementSibling;
                        }
                        const raw = (cur.innerText || '').trim();
                        if (raw) {
                            const linhas = raw
                                .split(/\\n+/)
                                .map(l => l.replace(/\\s+/g, ' ').trim())
                                .filter(l => l && !/^selecione (a resposta|respostas)\\s*\\*?$/i.test(l) && !/^este campo [ée] obrigat[oó]rio$/i.test(l));
                            if (linhas.length > 0) {
                                return [linhas.slice(0, 2).join(' | ').slice(0, 260), nameAttr, aria].filter(Boolean).join(' | ');
                            }
                        }
                        cur = cur.parentElement;
                    }
                    return [nameAttr, aria].filter(Boolean).join(' | ');
                }"""
            )
            or ""
        )
    except Exception:
        return ""


def _anexar_arquivos_aba3(pagina, container, arq_prescricao: str | None, arq_caderneta: str | None):
    inputs_file = container.locator("input[type='file']").all()
    if not inputs_file:
        inputs_file = pagina.locator("input[type='file']").all()

    presc_ok = False
    cad_ok = False
    restantes = []

    for inp in inputs_file:
        ctx = normalizar_texto(_obter_texto_pergunta_do_elemento(inp))
        if ("prescricao" in ctx or "receita" in ctx) and not presc_ok and arq_prescricao and os.path.exists(arq_prescricao):
            inp.set_input_files(arq_prescricao)
            pagina.wait_for_timeout(500)
            print(f"  [OK] Upload Prescrição <- '{arq_prescricao}'")
            presc_ok = True
        elif ("caderneta" in ctx or "carteira" in ctx) and not cad_ok and arq_caderneta and os.path.exists(arq_caderneta):
            inp.set_input_files(arq_caderneta)
            pagina.wait_for_timeout(500)
            print(f"  [OK] Upload Carteira/Caderneta <- '{arq_caderneta}'")
            cad_ok = True
        else:
            restantes.append(inp)

    if not presc_ok and restantes and arq_prescricao and os.path.exists(arq_prescricao):
        restantes[0].set_input_files(arq_prescricao)
        pagina.wait_for_timeout(500)
        print(f"  [OK] Upload #1 (Prescrição) <- '{arq_prescricao}'")
        restantes = restantes[1:]
    if not cad_ok and restantes and arq_caderneta and os.path.exists(arq_caderneta):
        restantes[0].set_input_files(arq_caderneta)
        pagina.wait_for_timeout(500)
        print(f"  [OK] Upload #2 (Carteira/Caderneta) <- '{arq_caderneta}'")


def _classificar_e_responder_select_aba3(
    pagina, sel, sid: str, dados: dict, unidade_escolhida: list[str]
) -> bool:
    ctx_norm = normalizar_texto(_obter_texto_pergunta_do_elemento(sel))

    # Abre para inspecionar opções reais disponíveis
    limpar_overlay_se_houver(pagina)
    sel.scroll_into_view_if_needed(timeout=2500)
    sel.click(timeout=4000)
    pagina.wait_for_timeout(300)
    opcoes = _coletar_opcoes_validas_overlay(pagina)
    textos_op = [t for _, t in opcoes]
    norms_op = [normalizar_texto(t) for t in textos_op]
    limpar_overlay_se_houver(pagina)

    if not textos_op:
        return False

    eh_sim_nao = len(norms_op) == 2 and set(norms_op) == {"sim", "nao"} or any(
        "confirmo, sob minha responsabilidade" in n for n in norms_op
    )

    if eh_sim_nao:
        if any(k in ctx_norm for k in ("tecnico", "regional de saude", "exerco essa funcao")):
            _selecionar_valores_em_mat_select(pagina, sel, [FIXO_TECNICO_REGIONAL], f"Técnico Regional (#{sid})")
            return True
        if any(k in ctx_norm for k in ("nao listado", "nao esta listado", "fora da lista")):
            _selecionar_valores_em_mat_select(pagina, sel, [FIXO_FORA_LISTA], f"Imunobiológico não listado (#{sid})")
            return True
        if any(k in ctx_norm for k in ("enviado", "unidade de saude", "entrega", "diferente", "solicitante")):
            _selecionar_valores_em_mat_select(pagina, sel, [FIXO_ENVIO_US], f"Envio Unidade de Saúde (#{sid})")
            return True
        print(f"  [AVISO] Pergunta Sim/Não não reconhecida (#{sid}): {ctx_norm[:120]}")
        return False

    # Classificação prioritária pelo formato real das opções (evita confundir subperguntas)
    if any(re.match(r"^\d{5,8}\s*-", t) for t in textos_op):
        cs_val = obter_valor_coluna(dados, COL_UNIDADE)
        escolhidos = _selecionar_valores_em_mat_select(pagina, sel, [cs_val], f"Unidade/CS (#{sid})")
        if escolhidos and not unidade_escolhida:
            unidade_escolhida.append(escolhidos[0])
        return True

    if any(n.startswith("regional ") for n in norms_op):
        _selecionar_valores_em_mat_select(pagina, sel, [FIXO_REGIONAL], f"Regional (#{sid})")
        return True

    if any(re.match(r"^\d{6}\s+", t) for t in textos_op):
        _selecionar_valores_em_mat_select(pagina, sel, [FIXO_MUNICIPIO], f"Município (#{sid})")
        return True

    if any(re.match(r"^\(\d+\)\s", t) for t in textos_op) or "indicacao" in ctx_norm:
        indicacoes = dividir_valores_planilha(obter_valor_coluna(dados, COL_INDICACAO))
        if indicacoes:
            _selecionar_valores_em_mat_select(pagina, sel, indicacoes, f"Indicação clínica (#{sid})")
            return True

    if any(n.startswith(("vacina ", "imunoglobulina", "soro ")) for n in norms_op) or "imunobiologico" in ctx_norm:
        vacinas = dividir_valores_planilha(obter_valor_coluna(dados, COL_VACINA))
        if vacinas:
            _selecionar_valores_em_mat_select(pagina, sel, vacinas, f"Imunobiológicos (#{sid})")
            return True

    if "municipio" in ctx_norm:
        _selecionar_valores_em_mat_select(pagina, sel, [FIXO_MUNICIPIO], f"Município (#{sid})")
        return True

    if "regional" in ctx_norm and "tecnico" not in ctx_norm:
        _selecionar_valores_em_mat_select(pagina, sel, [FIXO_REGIONAL], f"Regional (#{sid})")
        return True

    print(f"  [INFO] Select (#{sid}) ignorado (opções: {textos_op[:3]}).")
    return False


def _preencher_campos_texto_condicionais_3a_aba(pagina, container, dados: dict, unidade_escolhida: list[str]):
    for inp in container.locator("input.ng-invalid, textarea.ng-invalid").all():
        try:
            if not inp.is_visible():
                continue
            tipo = (inp.get_attribute("type") or "").lower()
            if tipo in {"hidden", "file", "checkbox", "radio"}:
                continue
            nome_attr = (inp.get_attribute("name") or "").strip()
            id_attr = (inp.get_attribute("id") or "").strip()
            placeholder = (inp.get_attribute("placeholder") or "").strip()
            aria = (inp.get_attribute("aria-label") or "").strip()
            rotulo_campo = nome_attr or aria or placeholder or id_attr or tipo
            rot_norm = normalizar_texto(f"{rotulo_campo} {placeholder}")

            eh_destino_entrega = "local_de_entrega" in rot_norm or "sala_de_vacina_de_destino" in rot_norm
            if eh_destino_entrega:
                unid_txt = (unidade_escolhida[0] if unidade_escolhida else "") or obter_valor_coluna(dados, COL_UNIDADE)
                texto = unid_txt or FIXO_MUNICIPIO
            elif "cpf" in rot_norm:
                texto = FIXO_CPF
            else:
                continue

            inp.scroll_into_view_if_needed(timeout=2000)
            inp.click(timeout=2500)
            inp.fill(texto)
            pagina.keyboard.press("Tab")
            print(f"  [OK] Campo obrigatório 3ª aba ({rotulo_campo}) <- '{texto}'")
        except Exception:
            continue


def _select_esta_sem_resposta(sel) -> bool:
    try:
        txt_norm = normalizar_texto(sel.inner_text() or "")
        if not txt_norm:
            return True
        if txt_norm.startswith(("selecione", "select")):
            return True
        return False
    except Exception:
        return False


def _responder_selects_pendentes_aba3(
    pagina, container, dados: dict, unidade_escolhida: list[str], selects_ignorados: set[str]
):
    for _passo in range(30):
        encontrou_pendente = False
        qtd = container.locator("mat-select").count()
        for i in range(qtd):
            sel = container.locator("mat-select").nth(i)
            try:
                if not sel.is_visible():
                    continue
                sid = (sel.get_attribute("id") or f"idx-{i}").strip()
                if sid in selects_ignorados or not _select_esta_sem_resposta(sel):
                    continue
                encontrou_pendente = True
                ok_resp = _classificar_e_responder_select_aba3(pagina, sel, sid, dados, unidade_escolhida)
                if not ok_resp or _select_esta_sem_resposta(sel):
                    selects_ignorados.add(sid)
                pagina.wait_for_timeout(350)
                break
            except Exception:
                selects_ignorados.add(sid if "sid" in locals() else f"idx-{i}")
                continue
        if not encontrou_pendente:
            break


def _preencher_aba_3_questionario(
    pagina, dados: dict, arq_prescricao: str | None, arq_caderneta: str | None
):
    container = _obter_container_etapa_ativa(pagina)

    _preencher_data_nascimento_aba3(pagina, container, obter_valor_coluna(dados, COL_NASCIMENTO))
    _preencher_cpf_aba3(pagina, container, FIXO_CPF, "CPF do paciente (somente números)")

    unidade_escolhida: list[str] = []
    selects_ignorados: set[str] = set()

    _responder_selects_pendentes_aba3(pagina, container, dados, unidade_escolhida, selects_ignorados)
    _anexar_arquivos_aba3(pagina, container, arq_prescricao, arq_caderneta)
    pagina.wait_for_timeout(400)
    _responder_selects_pendentes_aba3(pagina, container, dados, unidade_escolhida, selects_ignorados)
    _preencher_campos_texto_condicionais_3a_aba(pagina, container, dados, unidade_escolhida)


def _confirmar_salvamento_godata(pagina, url_antes: str) -> tuple[bool, str]:
    padrao_sucesso = re.compile(r"criad[oa]|salv[oa]|created|saved|sucesso|success", re.I)
    padrao_erro = re.compile(r"erro|error|inv[aá]lid|obrigat[oó]ri|required|falha|fail", re.I)

    for _ in range(40):
        pagina.wait_for_timeout(300)
        url_atual = (pagina.url or "").lower()
        if "/cases/create" not in url_atual and url_atual != url_antes.lower():
            return True, ""

        estado = pagina.evaluate(
            """() => {
                const visivel = (el) => {
                    const r = el.getBoundingClientRect();
                    const st = window.getComputedStyle(el);
                    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
                };
                const alerts = Array.from(document.querySelectorAll('.mat-snack-bar-container, .snack-bar-container, [role="alert"], .toast'))
                    .filter(visivel)
                    .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
                    .filter(Boolean);
                const matErrors = Array.from(document.querySelectorAll('mat-error, .mat-error'))
                    .filter(visivel)
                    .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
                    .filter(Boolean);
                const invalidos = Array.from(document.querySelectorAll('input.ng-invalid, textarea.ng-invalid, mat-select.ng-invalid'))
                    .filter(visivel)
                    .map(el => el.getAttribute('name') || el.id || 'campo');
                return { alerts, matErrors, invalidos };
            }"""
        )

        alerts_txt = " | ".join(estado.get("alerts") or [])
        if estado.get("matErrors") or (alerts_txt and padrao_erro.search(alerts_txt)):
            return False, obter_resumo_erros_tela(pagina)
        if alerts_txt and padrao_sucesso.search(alerts_txt) and not estado.get("invalidos"):
            return True, ""

    return False, obter_resumo_erros_tela(pagina)


def _avancar_e_salvar_caso(pagina) -> tuple[bool, str]:
    try:
        limpar_overlay_se_houver(pagina)
        padrao_salvar = re.compile(
            r"create case|criar caso|save|salvar|create|criar|finish|concluir|submit|enviar", re.I
        )

        for passo in range(3):
            botoes_candidatos = pagina.locator("button").all()
            for b in botoes_candidatos:
                try:
                    if not b.is_visible() or not b.is_enabled():
                        continue
                    txt_b = " ".join((b.inner_text() or "").split()).strip()
                    aria_b = (b.get_attribute("aria-label") or "").strip()
                    if padrao_salvar.search(f"{txt_b} {aria_b}") and not re.search(r"próximo|proximo|next|voltar|cancel", f"{txt_b} {aria_b}", re.I):
                        if not SALVAR_CASO_AO_FINAL:
                            print("  [INFO] SALVAR_CASO_AO_FINAL=False; clique final ignorado.")
                            return True, ""
                        url_antes = pagina.url or ""
                        b.scroll_into_view_if_needed(timeout=2500)
                        b.click(timeout=5000)
                        print(f"  [OK] Clicou no botão '{txt_b or aria_b}' para salvar.")
                        return _confirmar_salvamento_godata(pagina, url_antes)
                except Exception:
                    continue

            _, etapa_nome = _indice_etapa_ativa(pagina)
            if "feito" in normalizar_texto(etapa_nome) or "done" in normalizar_texto(etapa_nome):
                break

            avancou, motivo = clicar_proximo_e_confirmar(pagina, "Feito", f"Etapa final ({passo + 1})")
            if not avancou:
                return False, motivo

        return False, "Botão final de criar/salvar não encontrado ou não confirmou — " + obter_resumo_erros_tela(pagina)
    except Exception as e:
        return False, f"Falha ao salvar: {e}"


def preencher_caso_na_pagina(
    pagina, dados: dict, arq_prescricao: str | None, arq_caderneta: str | None, num_linha: int
) -> tuple[bool, str]:
    if not ir_para_adicionar_caso(pagina):
        salvar_print_seguro(pagina, f"erro_linha_{num_linha}.png")
        return False, "Formulário '1 Pessoal' não abriu a tempo"

    print("\n--- Aba 1 Pessoal ---")
    preencher_por_name(pagina, "firstName", obter_valor_coluna(dados, COL_NOME), "Nome completo")
    preencher_por_name(pagina, "middleName", obter_valor_coluna(dados, COL_MAE), "Nome completo da mãe")
    preencher_por_name(pagina, "city", obter_valor_coluna(dados, COL_BAIRRO), "Bairro")
    preencher_por_name(pagina, "addressLine1", obter_valor_coluna(dados, COL_ENDERECO), "Logradouro e número")
    selecionar_dropdown_por_rotulo(pagina, "Sexo ao nascimento", obter_valor_coluna(dados, COL_SEXO), "Sexo ao nascimento")
    selecionar_dropdown_por_rotulo(pagina, "Local", FIXO_LOCAL, "Local")

    ok_aba2, motivo_aba2 = clicar_proximo_e_confirmar(pagina, "Epidemiologia", "2 Epidemiologia")
    if not ok_aba2:
        salvar_print_seguro(pagina, f"erro_linha_{num_linha}.png")
        return False, motivo_aba2

    print("\n--- Aba 2 Epidemiologia ---")
    selecionar_dropdown_por_rotulo(pagina, "Classificação", FIXO_CLASSIFICACAO, "Classificação")
    preencher_data_hoje_por_rotulo(pagina, "Data de notificação", "Data de notificação")
    selecionar_dropdown_por_rotulo(pagina, "Situação ao final do acompanhamento", FIXO_SITUACAO, "Situação ao final do acompanhamento")

    ok_aba3, motivo_aba3 = clicar_proximo_e_confirmar(pagina, "Questionário", "3 Questionário")
    if not ok_aba3:
        salvar_print_seguro(pagina, f"erro_linha_{num_linha}.png")
        return False, motivo_aba3

    print("\n--- Aba 3 Questionário ---")
    _preencher_aba_3_questionario(pagina, dados, arq_prescricao, arq_caderneta)

    salvou, motivo_save = _avancar_e_salvar_caso(pagina)
    if not salvou:
        salvar_print_seguro(pagina, f"erro_salvar_linha_{num_linha}.png")
        return False, motivo_save
    return True, ""


def main():
    os.makedirs(PASTA_LOGS, exist_ok=True)
    log_hist = os.path.join(PASTA_LOGS, f"execucao_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
    logger = TeeLogger(ARQUIVO_LOG, log_hist)
    sys.stdout = logger
    sys.stderr = logger

    salvos = 0
    falhas = 0

    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=False, args=["--disable-translate", "--lang=en-US"])
        pagina = navegador.new_context(locale="en-US").new_page()
        try:
            abrir_godata_e_logar(pagina, URL_GODATA)
            credenciais = obter_credenciais()
            aba_planilha = abrir_aba_planilha(credenciais)
            todas_linhas = ler_linhas_planilha_aba(aba_planilha)
            pendentes = [
                (nl, d)
                for nl, d in todas_linhas
                if linha_tem_dados_minimos(d) and linha_precisa_rodar_status(d)
            ]
            print(f"Planilha '{NOME_PLANILHA_DRIVE}' lida: {len(todas_linhas)} linha(s) | pendentes: {len(pendentes)}")
            alvo = (
                pendentes[:1]
                if PROCESSAR_APENAS_PRIMEIRA_LINHA
                else pendentes[: LIMITE_LINHAS_POR_EXECUCAO or len(pendentes)]
            )
            servico_drive = build("drive", "v3", credentials=credenciais) if BAIXAR_ANEXOS_DRIVE else None

            for num_linha, dados in alvo:
                nome_pac = obter_valor_coluna(dados, COL_NOME)
                print(f"\n>>> Processando linha {num_linha}: {nome_pac}")
                try:
                    arq_prescricao = (
                        baixar_anexo_drive(servico_drive, obter_valor_coluna(dados, COL_PRESCRICAO), "prescricao_medica")
                        if servico_drive
                        else None
                    )
                    arq_caderneta = (
                        baixar_anexo_drive(servico_drive, obter_valor_coluna(dados, COL_CADERNETA), "caderneta_vacina")
                        if servico_drive
                        else None
                    )
                    ok, motivo = preencher_caso_na_pagina(pagina, dados, arq_prescricao, arq_caderneta, num_linha)
                except Exception as exc_linha:
                    traceback.print_exc()
                    salvar_print_seguro(pagina, f"erro_linha_{num_linha}.png")
                    ok, motivo = False, f"Exceção inesperada: {exc_linha}"

                agora_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                if ok:
                    salvos += 1
                    registrar_status_planilha(aba_planilha, num_linha, f"Inserido no Go.Data - {agora_str}")
                    if MARCAR_LINHA_COMO_PROCESSADA:
                        registrar_processado(montar_chave_linha(num_linha, dados))
                else:
                    falhas += 1
                    registrar_status_planilha(aba_planilha, num_linha, f"Não inserido - {motivo} ({agora_str})")
                pagina.wait_for_timeout(INTERVALO_ENTRE_LINHAS_MS)

            print(f"\n=== RESUMO: salvos={salvos} | falhas={falhas} ===")
        except Exception:
            traceback.print_exc()
        finally:
            try:
                navegador.close()
            except Exception:
                pass
            logger.fechar()


if __name__ == "__main__":
    main()
