import time
from playwright.sync_api import sync_playwright

URL_GODATA = " https://godata.saude.sc.gov.br/auth/login"


def main():
    with sync_playwright() as p:
        navegador = p.chromium.launch(
            headless=False,
            args=["--disable-translate", "--lang=en-US"],
        )
        contexto = navegador.new_context(locale="en-US")
        pagina = contexto.new_page()
        pagina.goto(URL_GODATA)

        print("\n=== MODO INSPETOR DO GO.DATA ===")
        print("1. Faça login e abra a tela de cadastro/edição que você quer mapear")
        print("   (ex: já dentro de um caso / aba Details / Addresses / Questionnaire).")
        print("2. Volte aqui na telinha preta e aperte ENTER.")
        input("\nPressione ENTER quando a tela do Go.Data estiver aberta...")

        print("\n--- BOTÕES E LINKS VISÍVEIS ---")
        for el in pagina.locator("button, a[role='button'], [role='tab']").all():
            if el.is_visible():
                txt = " ".join(el.inner_text().split())
                if txt:
                    print(f"  [BOTÃO/ABA] texto='{txt}'")

        print("\n--- CAMPOS DE TEXTO / DATA / ARQUIVO (INPUT / TEXTAREA) ---")
        for inp in pagina.locator("input, textarea").all():
            if inp.is_visible() or inp.get_attribute("type") == "file":
                tipo = inp.get_attribute("type") or "text"
                placeholder = inp.get_attribute("placeholder") or ""
                aria = inp.get_attribute("aria-label") or ""
                nome = inp.get_attribute("name") or ""
                id_attr = inp.get_attribute("id") or ""
                print(
                    f"  [INPUT] type='{tipo}' id='{id_attr}' name='{nome}' "
                    f"placeholder='{placeholder}' aria-label='{aria}'"
                )

        print("\n--- SELECTS / DROPDOWNS ---")
        for sel in pagina.locator("select, [role='combobox'], mat-select, ng-select").all():
            if sel.is_visible():
                txt = " ".join(sel.inner_text().split())[:80]
                aria = sel.get_attribute("aria-label") or ""
                id_attr = sel.get_attribute("id") or ""
                print(
                    f"  [SELECT] id='{id_attr}' aria-label='{aria}' texto='{txt}'"
                )

        print("\n--- RÓTULOS / TEXTOS DE CAMPO PRÓXIMOS ---")
        for lbl in pagina.locator("label, mat-label, .mat-form-field-label").all():
            if lbl.is_visible():
                txt = " ".join(lbl.inner_text().split())
                if txt:
                    print(f"  [LABEL] '{txt}'")

        print("\nPronto! Janela ficará aberta por 30 segundos.")
        time.sleep(30)
        navegador.close()


if __name__ == "__main__":
    main()