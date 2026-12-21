from playwright.sync_api import sync_playwright
import time

print("Iniciando o navegador...")

with sync_playwright() as p:
    navegador = p.chromium.launch(headless=False)
    pagina = navegador.new_page()
    pagina.goto("https://www.google.com")
    print("Navegador aberto! Vou esperar 15 segundos.")
    time.sleep(15)
    navegador.close()

print("Teste finalizado!")