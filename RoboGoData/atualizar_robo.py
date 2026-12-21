import py_compile

ARQUIVO = "teste_pessoal.py"

with open(ARQUIVO, "r", encoding="utf-8") as f:
    codigo = f.read()

definicao_cpf_otimizada = """def _preencher_cpf_000_v7(pagina, valor: object, rotulo_log: str):
    try:
        cpf_alvo = str(valor).strip() if valor is not None and str(valor).strip() else "00000000000"
        campo = pagina.locator("input[name*='cpf' i], textarea[name*='cpf' i]").first
        if campo.count() == 0:
            print(f"  [AVISO] {rotulo_log}: campo CPF não encontrado no DOM.")
            return

        if not campo.is_visible():
            for gat in pagina.locator("mat-expansion-panel-header, .mat-expansion-panel-header, [role='tab']").all():
                try:
                    if not gat.is_visible():
                        continue
                    t = normalizar_texto(gat.inner_text() or "")
                    if any(k in t for k in ("cpf", "identificacao", "identificação", "paciente", "dados", "cadastro")):
                        gat.scroll_into_view_if_needed(timeout=1500)
                        gat.click(timeout=1500)
                        pagina.wait_for_timeout(200)
                        if campo.is_visible():
                            break
                except Exception:
                    continue

        if campo.is_visible():
            campo.scroll_into_view_if_needed(timeout=2000)
            campo.click(timeout=2500)
            campo.fill(cpf_alvo)
            pagina.keyboard.press("Tab")
            print(f"  [OK] {rotulo_log} <- '{cpf_alvo}'")
            return

        el_handle = campo.element_handle(timeout=1500)
        if el_handle:
            pagina.evaluate(
                '''([el, val]) => {
                    if (!el) return;
                    el.value = val;
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: true }));
                }''',
                [el_handle, cpf_alvo],
            )
            print(f"  [OK] {rotulo_log} (DOM oculto) <- '{cpf_alvo}'")
        else:
            print(f"  [AVISO] {rotulo_log}: não foi possível obter handle do campo.")
    except Exception as e:
        print(f"  [AVISO] Erro ao preencher {rotulo_log}: {e}")
"""

codigo_limpo = codigo.replace(
    '_preencher_cpf_v5(pagina, FIXO_CPF, "CPF do paciente (somente números)")',
    '_preencher_cpf_000_v7(pagina, globals().get("FIXO_CPF", "00000000000"), "CPF do paciente (somente números)")',
)

if "def _preencher_cpf_000_v7(" not in codigo_limpo:
    alvo = "def preencher_caso_na_pagina("
    if alvo in codigo_limpo:
        codigo_limpo = codigo_limpo.replace(alvo, definicao_cpf_otimizada + "\n\n\n" + alvo, 1)
    else:
        codigo_limpo = definicao_cpf_otimizada + "\n\n\n" + codigo_limpo

with open(ARQUIVO, "w", encoding="utf-8") as f:
    f.write(codigo_limpo)

py_compile.compile(ARQUIVO, doraise=True)
print("SUCESSO! Novo atualizar_robo.py aplicado e validado.")