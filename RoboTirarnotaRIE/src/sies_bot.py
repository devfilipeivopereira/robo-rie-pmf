"""Automação do SIES (sies.saude.gov.br) com Playwright em navegador visível."""

from __future__ import annotations

import base64
import os
import re
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .config_manager import normalize_text
from .models import BatchPlan, SiesDoseItem, SiesResult

LogCallback = Callable[[str], None]
ConfirmCallback = Callable[[str, str], bool]


def _slugify(text: str) -> str:
    norm = normalize_text(text)
    return re.sub(r"[^A-Z0-9]+", "_", norm).strip("_")[:40] or "CS"


def extract_pedido_info(page_text: str) -> tuple[str, str]:
    """Extrai (cd_pedido, dt_pedido) do texto visível de sucesso_pedido.asp."""
    m_num = re.search(r"N[úu]mero\s+do\s+Pedido\s*:?\s*(\d+)", page_text, re.IGNORECASE)
    m_dt = re.search(
        r"Data\s+do\s+Pedido\s*:?\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})",
        page_text,
        re.IGNORECASE,
    )
    cd_pedido = m_num.group(1) if m_num else ""
    dt_pedido = m_dt.group(1) if m_dt else ""
    return cd_pedido, dt_pedido


def extract_nfm_number(page_text: str) -> str:
    """Extrai o Número da NFM do texto visível de sucesso_nfm.asp."""
    m = re.search(r"N[úu]mero\s+da\s+NFM\s*:?\s*(\d+)", page_text, re.IGNORECASE)
    return m.group(1) if m else ""


def extract_boleto_url_from_onclick(onclick: str) -> str:
    """Extrai a URL 'boletonfm.asp?...' do atributo onclick do botão Visualizar em mostra_nfm.asp."""
    m = re.search(r"'(boletonfm\.asp[^']*)'", onclick or "", re.IGNORECASE)
    if not m:
        return ""
    return "http://sies.saude.gov.br/" + m.group(1).lstrip("/")


def print_pdf_windows(pdf_path: Path, log: LogCallback) -> bool:
    """Envia o arquivo PDF salvo para a impressora padrão do Windows."""
    if os.name != "nt":
        log("Impressão automática suportada apenas no Windows; PDF salvo localmente.")
        return False
    try:
        os.startfile(str(pdf_path), "print")  # type: ignore[attr-defined]
        log(f"Arquivo enviado para a impressora padrão do Windows: {pdf_path.name}")
        return True
    except OSError as exc:
        log(
            f"Aviso: não foi possível enviar o PDF direto para a impressora ({exc}). "
            f"O PDF foi salvo em: {pdf_path}"
        )
        return False


class SiesBot:
    """Automatiza o ciclo completo no SIES com navegador visível e verificações de segurança."""

    BASE_URL = "http://sies.saude.gov.br"

    def __init__(
        self,
        sies_cfg: dict[str, Any],
        pdf_dir: Path,
        log_fn: LogCallback | None = None,
        confirm_fn: ConfirmCallback | None = None,
    ) -> None:
        self.cfg = sies_cfg
        self.pdf_dir = pdf_dir
        self.log = log_fn or (lambda msg: None)
        self.confirm = confirm_fn
        self.timeout_ms = max(30, int(sies_cfg.get("timeout_seconds", 90) or 90)) * 1000
        self.last_dialog_message = ""

    def _goto_with_retry(self, page, url: str, retries: int = 3) -> None:
        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                return
            except Exception as exc:
                last_err = exc
                self.log(f"SIES demorou para responder ({attempt}/{retries}): {exc}")
                time.sleep(2)
        raise RuntimeError(f"Não foi possível abrir {url} após {retries} tentativas: {last_err}")

    def _attach_handlers(self, context, page) -> None:
        def on_dialog(dialog):
            self.last_dialog_message = dialog.message
            self.log(f"[Alerta SIES] {dialog.message}")
            dialog.accept()

        page.on("dialog", on_dialog)

        def on_new_page(new_page):
            try:
                new_page.wait_for_load_state("domcontentloaded", timeout=10000)
                if "transferencia.asp" in (new_page.url or "").lower():
                    new_page.close()
            except Exception:
                pass

        context.on("page", on_new_page)

    def _login(self, page) -> None:
        login_url = str(self.cfg.get("url", f"{self.BASE_URL}/senha.asp")).strip()
        username = str(self.cfg.get("username", "")).strip()
        password = str(self.cfg.get("password", "")).strip()

        self.log(f"Abrindo SIES ({login_url})...")
        self._goto_with_retry(page, login_url)

        if username and password:
            self.log("Preenchendo login do SIES...")
            page.locator('input[name="tx_loginname"]').wait_for(state="visible", timeout=self.timeout_ms)
            page.fill('input[name="tx_loginname"]', username)
            page.fill('input[name="tx_senha"]', password)
            with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
                page.click('input[type="image"][src*="botao_ok.jpg"]')
            if "senha.asp" in page.url.lower():
                raise RuntimeError(
                    "O SIES permaneceu na tela de login. Verifique usuário, senha ou se o sistema pediu troca de senha."
                )
            self.log("Login no SIES realizado com sucesso!")
        else:
            self.log("Usuário/senha do SIES não salvos — aguardando login manual no navegador...")
            if self.confirm:
                ok = self.confirm(
                    "Login no SIES",
                    "Faça o login no SIES na janela do navegador que abriu.\n\n"
                    "Assim que entrar no Menu Principal, clique em SIM para o robô continuar.",
                )
                if not ok:
                    raise RuntimeError("Operação cancelada pelo usuário durante o login no SIES.")
            else:
                page.wait_for_url(lambda u: "senha.asp" not in u.lower(), timeout=180000)

    def _step_select_materials(self, page, plan: BatchPlan) -> None:
        url = f"{self.BASE_URL}/seleciona_material_externo.asp"
        self.log("Etapa 1/7: Abrindo Pedido Externo (Seleção de Materiais)...")
        self._goto_with_retry(page, url)

        select_loc = page.locator("select#cd_entidade_destino")
        select_loc.wait_for(state="visible", timeout=self.timeout_ms)
        current_val = select_loc.input_value()

        if current_val != plan.sies_codigo:
            self.log(f"Selecionando Solicitante: {plan.sies_nome} (cód. {plan.sies_codigo})...")
            with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
                select_loc.select_option(plan.sies_codigo)
            page.locator("select#cd_entidade_destino").wait_for(state="visible", timeout=self.timeout_ms)

        # Marca cada insumo exigido na tabela RELAÇÃO DE INSUMOS
        rows = page.locator("table tr")
        row_count = rows.count()

        wanted = [(item, normalize_text(item.sies_insumo), normalize_text(item.sies_unidade)) for item in plan.sies_items]
        matched_keys: set[tuple[str, str]] = set()

        for i in range(row_count):
            row = rows.nth(i)
            cb = row.locator('input[type="checkbox"][name="cd_insumo_unidade"]')
            if cb.count() == 0:
                continue
            cells = row.locator("td")
            if cells.count() < 3:
                continue
            insumo_txt = normalize_text(cells.nth(1).inner_text())
            unidade_txt = normalize_text(cells.nth(2).inner_text())

            for item, w_insumo, w_unidade in wanted:
                if insumo_txt == w_insumo and (not w_unidade or unidade_txt == w_unidade):
                    if not cb.first.is_checked():
                        cb.first.check()
                    matched_keys.add((w_insumo, w_unidade))
                    self.log(f"  ✓ Marcado: {item.sies_insumo} ({item.sies_unidade}) -> {item.qtd_total} dose(s)")

        missing = [
            f"{item.sies_insumo} ({item.sies_unidade})"
            for item, wi, wu in wanted
            if (wi, wu) not in matched_keys
        ]
        if missing:
            raise RuntimeError(
                "Os seguintes insumos não foram encontrados (ou estão sem checkbox) no SIES:\n"
                + "\n".join(f"- {m}" for m in missing)
            )

        self.log("Avançando para a tela de quantidades...")
        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click('input[type="image"][src*="botao_ok.jpg"]')

    def _step_fill_quantities(self, page, plan: BatchPlan) -> None:
        self.log("Etapa 2/7: Preenchendo quantidades em doses e Justificativa = ROTINA...")
        page.locator('select[name="cd_tipo_nota"]').wait_for(state="visible", timeout=self.timeout_ms)

        justificativa = str(self.cfg.get("justificativa_code", "27")).strip() or "27"
        page.select_option('select[name="cd_tipo_nota"]', justificativa)

        # Mapeia cada linha da tabela de quantidades pelo nome do insumo + unidade
        qty_inputs = page.locator('input[name^="nu_qtd_solicitada"]')
        total_rows = qty_inputs.count()
        if total_rows == 0:
            raise RuntimeError("Nenhum campo de quantidade encontrado em inclui_pedido_externo.asp.")

        wanted_by_key: dict[tuple[str, str], SiesDoseItem] = {
            (normalize_text(it.sies_insumo), normalize_text(it.sies_unidade)): it
            for it in plan.sies_items
        }
        wanted_by_name: dict[str, SiesDoseItem] = {
            normalize_text(it.sies_insumo): it for it in plan.sies_items
        }

        for idx in range(total_rows):
            inp = qty_inputs.nth(idx)
            row = inp.locator("xpath=ancestor::tr[1]")
            row_text = normalize_text(row.inner_text())

            matched_item: SiesDoseItem | None = None
            for (wi, wu), it in wanted_by_key.items():
                if wi in row_text and (not wu or wu in row_text):
                    matched_item = it
                    break
            if not matched_item:
                for wi, it in wanted_by_name.items():
                    if wi in row_text:
                        matched_item = it
                        break

            if matched_item:
                inp.fill(str(matched_item.qtd_total))
                inp.dispatch_event("blur")
                self.log(f"  ✓ Quantidade preenchida: {matched_item.sies_insumo} = {matched_item.qtd_total} dose(s)")
            elif "DILUENTE" in row_text:
                # Caso o SIES já exiba o diluente automático nesta etapa (ex.: HIB)
                for it in plan.sies_items:
                    if "HIB" in normalize_text(it.sies_insumo) and "HIB" in row_text:
                        if not inp.input_value().strip():
                            inp.fill(str(it.qtd_total))
                            inp.dispatch_event("blur")
                            self.log(f"  ✓ Diluente automático preenchido: {it.qtd_total}")
                        break

        self.log("Avançando para confirmação do pedido...")
        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click('input[type="image"][src*="botao_ok.jpg"]')

    def _step_confirm_pedido(self, page) -> tuple[str, str]:
        self.log("Etapa 3/7: Confirmando Pedido Externo...")
        page.locator('input[type="image"][src*="botao_ok.jpg"]').wait_for(
            state="visible", timeout=self.timeout_ms
        )
        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click('input[type="image"][src*="botao_ok.jpg"]')

        body_text = page.inner_text("body")
        cd_pedido, dt_pedido = extract_pedido_info(body_text)
        if not cd_pedido:
            raise RuntimeError(
                "Não foi possível capturar o Número do Pedido em sucesso_pedido.asp. "
                f"URL atual: {page.url}"
            )
        self.log(f"  ✓ Pedido Externo criado com sucesso: Nº {cd_pedido} ({dt_pedido})")
        return cd_pedido, dt_pedido

    def _step_authorize_at(self, page, plan: BatchPlan, cd_pedido: str, dt_pedido: str) -> None:
        origem = str(self.cfg.get("cd_entidade_origem", "12277")).strip() or "12277"
        url = (
            f"{self.BASE_URL}/autoriza_pedido_at.asp?"
            f"cd_pedido={quote(cd_pedido)}"
            f"&dt_pedido={quote(dt_pedido)}"
            f"&cd_situacao=2"
            f"&cd_entidade_origem={quote(origem)}"
            f"&cd_entidade_destino={quote(plan.sies_codigo)}"
        )
        self.log(f"Etapa 4/7: 1ª Autorização (Área Técnica) do Pedido {cd_pedido}...")
        self._goto_with_retry(page, url)

        master_cb = page.locator('input[name="lo_liberado_todo"]')
        master_cb.wait_for(state="visible", timeout=self.timeout_ms)

        # Validação de segurança: checa se algum item veio bloqueado por falta de estoque
        item_cbs = page.locator('input[type="checkbox"][name^="lo_liberado"]:not([name="lo_liberado_todo"])')
        blocked_items: list[str] = []
        for idx in range(item_cbs.count()):
            cb = item_cbs.nth(idx)
            if cb.is_disabled():
                row_txt = cb.locator("xpath=ancestor::tr[1]").inner_text().strip()
                blocked_items.append(row_txt.splitlines()[0] if row_txt else f"Item {idx + 1}")
        if blocked_items:
            raise RuntimeError(
                f"Pedido {cd_pedido} criado, mas a 1ª Autorização foi interrompida porque há item(ns) "
                "com estoque zerado/bloqueado no SIES:\n"
                + "\n".join(f"- {b}" for b in blocked_items)
            )

        if not master_cb.is_checked():
            master_cb.click()
            time.sleep(0.4)

        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click("#botaoOKAguarde")

        if "sucesso_autoriza_pedido_at.asp" not in page.url.lower():
            raise RuntimeError(f"1ª Autorização não chegou à tela de sucesso (URL: {page.url}).")
        self.log(f"  ✓ 1ª Autorização concluída para o Pedido {cd_pedido}!")

    def _step_authorize_coord(self, page, plan: BatchPlan, cd_pedido: str, dt_pedido: str) -> None:
        origem = str(self.cfg.get("cd_entidade_origem", "12277")).strip() or "12277"
        url = (
            f"{self.BASE_URL}/autoriza_pedido_coord.asp?"
            f"cd_pedido={quote(cd_pedido)}"
            f"&dt_pedido={quote(dt_pedido)}"
            f"&cd_entidade_origem={quote(origem)}"
            f"&cd_entidade_destino={quote(plan.sies_codigo)}"
        )
        self.log(f"Etapa 5/7: 2ª Autorização (Coordenação) do Pedido {cd_pedido}...")
        self._goto_with_retry(page, url)

        master_cb = page.locator('input[name="lo_liberado_todo"]')
        master_cb.wait_for(state="visible", timeout=self.timeout_ms)
        if not master_cb.is_checked():
            master_cb.click()
            time.sleep(0.4)

        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click('input[type="image"][src*="botao_ok.jpg"]')

        if "sucesso_autoriza_pedido_coord.asp" not in page.url.lower():
            raise RuntimeError(f"2ª Autorização não chegou à tela de sucesso (URL: {page.url}).")
        self.log(f"  ✓ 2ª Autorização concluída para o Pedido {cd_pedido}!")

    def _step_create_nfm(
        self,
        page,
        plan: BatchPlan,
        cd_pedido: str,
        dt_pedido: str,
        obs_nfm: str,
        assisted_mode: bool,
    ) -> str:
        origem = str(self.cfg.get("cd_entidade_origem", "12277")).strip() or "12277"
        url = (
            f"{self.BASE_URL}/cad_nfm.asp?"
            f"cd_pedido={quote(cd_pedido)}"
            f"&dt_pedido={quote(dt_pedido)}"
            f"&cd_entidade_origem={quote(origem)}"
            f"&cd_entidade_destino={quote(plan.sies_codigo)}"
            f"&cd_situacao=16&altera=1"
        )
        self.log(f"Etapa 6/7: Elaborando NFM do Pedido {cd_pedido}...")
        self._goto_with_retry(page, url)

        page.locator('select[name="cd_tipo_nota"]').wait_for(state="visible", timeout=self.timeout_ms)
        tipo_mov = str(self.cfg.get("tipo_movimento_code", "13")).strip() or "13"
        tipo_transp = str(self.cfg.get("tipo_transporte_code", "2")).strip() or "2"

        page.select_option('select[name="cd_tipo_nota"]', tipo_mov)
        page.select_option('select[name="cd_tipo_transporte"]', tipo_transp)

        obs_final = obs_nfm.strip() if obs_nfm is not None else ""
        if obs_final:
            page.fill('textarea[name="tx_obs_nfm"]', obs_final)

        master_cb = page.locator('input[name="lo_liberado_todo"]')
        if not master_cb.is_checked():
            master_cb.click()
            time.sleep(0.4)

        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click('input[type="image"][src*="botao_ok.jpg"]')

        # Tela conf_nfm.asp (lotes FEFO já pré-selecionados automaticamente pelo SIES)
        page.locator("#botaoOKAguarde").wait_for(state="visible", timeout=self.timeout_ms)
        self.log("Tela de confirmação da NFM aberta (lote FEFO mais próximo pré-selecionado pelo SIES).")

        if assisted_mode and self.confirm:
            ok = self.confirm(
                "Confirmar emissão da Nota (NFM)",
                f"Confira a tela da NFM no SIES para {plan.cs_name} (Pedido {cd_pedido}).\n\n"
                "Clique em SIM para gravar a Nota de Fornecimento definitiva,\n"
                "ou em NÃO para cancelar sem gravar.",
            )
            if not ok:
                raise RuntimeError(
                    f"Emissão da NFM cancelada na conferência final (Pedido {cd_pedido} permanece autorizado no SIES)."
                )

        with page.expect_navigation(wait_until="domcontentloaded", timeout=self.timeout_ms):
            page.click("#botaoOKAguarde")

        body_text = page.inner_text("body")
        cd_nfm = extract_nfm_number(body_text)
        if not cd_nfm:
            raise RuntimeError(
                f"Não foi possível capturar o Número da NFM em sucesso_nfm.asp (URL: {page.url})."
            )
        self.log(f"  ✓ NOTA DE FORNECIMENTO GRAVADA COM SUCESSO! Nº da NFM: {cd_nfm}")
        return cd_nfm

    def _step_open_and_print_boleto(
        self,
        context,
        page,
        plan: BatchPlan,
        cd_nfm: str,
        auto_print: bool,
    ) -> tuple[str | None, bool]:
        self.log(f"Etapa 7/7: Abrindo boleto limpo da NFM {cd_nfm} (via mostra_nfm.asp)...")
        mostra_url = f"{self.BASE_URL}/mostra_nfm.asp?cd_nfm={quote(cd_nfm)}"
        self._goto_with_retry(page, mostra_url)

        vis_link = page.locator('a[onclick*="boletonfm.asp"]').first
        vis_link.wait_for(state="visible", timeout=self.timeout_ms)
        onclick_attr = vis_link.get_attribute("onclick") or ""
        boleto_url = extract_boleto_url_from_onclick(onclick_attr)

        boleto_page = context.new_page()
        boleto_page.set_default_timeout(self.timeout_ms)
        boleto_page.set_default_navigation_timeout(self.timeout_ms)

        if boleto_url:
            self._goto_with_retry(boleto_page, boleto_url)
        else:
            with context.expect_page(timeout=self.timeout_ms) as popup_info:
                vis_link.click()
            boleto_page.close()
            boleto_page = popup_info.value
            boleto_page.wait_for_load_state("domcontentloaded", timeout=self.timeout_ms)

        boleto_text = boleto_page.inner_text("body")
        if "ORA-00936" in boleto_text or "error '80004005'" in boleto_text:
            raise RuntimeError("O servidor do SIES retornou erro ao gerar o boleto da NFM.")

        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = self.pdf_dir / f"NFM_{cd_nfm}_{_slugify(plan.cs_name)}.pdf"

        pdf_saved: str | None = None
        try:
            # Usa CDP Page.printToPDF — funciona mesmo com Chromium visível (headed)!
            cdp = context.new_cdp_session(boleto_page)
            pdf_result = cdp.send(
                "Page.printToPDF",
                {
                    "printBackground": True,
                    "preferCSSPageSize": True,
                    "marginTop": 0.4,
                    "marginBottom": 0.4,
                    "marginLeft": 0.4,
                    "marginRight": 0.4,
                },
            )
            pdf_bytes = base64.b64decode(pdf_result["data"])
            pdf_path.write_bytes(pdf_bytes)
            pdf_saved = str(pdf_path)
            self.log(f"  ✓ PDF da NFM salvo em: {pdf_path}")
        except Exception as exc:
            self.log(f"Aviso ao gerar PDF via CDP ({exc}). Salvando HTML da nota como backup...")
            html_backup = self.pdf_dir / f"NFM_{cd_nfm}_{_slugify(plan.cs_name)}.html"
            html_backup.write_text(boleto_page.content(), encoding="utf-8")
            pdf_saved = str(html_backup)

        printed = False
        if auto_print and pdf_saved and pdf_saved.lower().endswith(".pdf"):
            printed = print_pdf_windows(Path(pdf_saved), self.log)

        return pdf_saved, printed

    def emit_note_for_batch(
        self,
        plan: BatchPlan,
        obs_nfm: str,
        assisted_mode: bool = True,
        auto_print: bool = True,
        on_pedido_created: Callable[[str, str], None] | None = None,
    ) -> SiesResult:
        """Executa todo o fluxo do SIES para um lote de CS e retorna o SiesResult."""
        if not plan.requires_sies_note:
            raise ValueError("Este lote não possui vacinas que exijam nota no SIES.")
        if not plan.sies_codigo:
            raise ValueError(f"O CS '{plan.cs_name}' não possui código SIES configurado.")

        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False, args=["--start-maximized"])
            context = browser.new_context(no_viewport=True)
            page = context.new_page()
            page.set_default_timeout(self.timeout_ms)
            page.set_default_navigation_timeout(self.timeout_ms)
            self._attach_handlers(context, page)

            try:
                self._login(page)
                self._step_select_materials(page, plan)
                self._step_fill_quantities(page, plan)
                cd_pedido, dt_pedido = self._step_confirm_pedido(page)
                if on_pedido_created:
                    on_pedido_created(cd_pedido, dt_pedido)

                self._step_authorize_at(page, plan, cd_pedido, dt_pedido)
                self._step_authorize_coord(page, plan, cd_pedido, dt_pedido)
                cd_nfm = self._step_create_nfm(
                    page,
                    plan,
                    cd_pedido,
                    dt_pedido,
                    obs_nfm=obs_nfm,
                    assisted_mode=assisted_mode,
                )
                pdf_path, printed = self._step_open_and_print_boleto(
                    context,
                    page,
                    plan,
                    cd_nfm,
                    auto_print=auto_print,
                )

                if assisted_mode and not printed and self.confirm:
                    self.confirm(
                        f"Boleto NFM {cd_nfm} aberto",
                        f"A nota {cd_nfm} está aberta no navegador (e salva em PDF).\n"
                        "Clique em SIM para fechar o navegador do SIES e prosseguir para o e-mail.",
                    )

                return SiesResult(
                    cd_pedido=cd_pedido,
                    dt_pedido=dt_pedido,
                    cd_nfm=cd_nfm,
                    pdf_path=pdf_path,
                    printed=printed,
                )
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    def test_open_login(self) -> str:
        """Abre rapidamente a página de login do SIES em modo visível para testar Playwright e rede."""
        from playwright.sync_api import sync_playwright

        login_url = str(self.cfg.get("url", f"{self.BASE_URL}/senha.asp")).strip()
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(self.timeout_ms)
            self._attach_handlers(context, page)
            try:
                self._goto_with_retry(page, login_url)
                title = page.title()
                has_user = page.locator('input[name="tx_loginname"]').count() > 0
                has_pass = page.locator('input[name="tx_senha"]').count() > 0
                time.sleep(1.5)
                return (
                    f"SIES acessível via Playwright!\n"
                    f"Título: {title}\n"
                    f"Campos de login detectados: Usuário={has_user}, Senha={has_pass}"
                )
            finally:
                browser.close()
