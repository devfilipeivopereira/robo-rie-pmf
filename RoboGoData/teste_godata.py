from datetime import datetime
import os
import re
import time
import gdown
import gspread
from google.oauth2.service_account import Credentials
from playwright.sync_api import sync_playwright

# ==========================================
# CONFIGURAÇÕES (AJUSTE AQUI)
# ==========================================
NOME_PLANILHA_DRIVE = "RIE 2027"
URL_GODATA = " https://godata.saude.sc.gov.br/auth/login"
PASTA_ANEXOS = "anexos_temp"

# Mapeamento conforme sua tabela de mapeamento
MAPA = {
    "col_nome": "Nome do paciente",
    "col_mae": "Nome da mãe",
    "col_sexo": "sexo",
    "col_bairro": "bairro",
    "col_endereco": "endereço completo",
    "col_nascimento": "Data de nascimento",
    "col_unidade": "cs responsável pela solicitação",
    "col_prescricao": "anexar prescrição médica",
    "col_caderneta": "caderneta de vacina",
    "col_indicacao": "indicação clínica",
    "col_vacina": "vacina",
    "fixo_local": "florianópolis",
    "fixo_cpf": "00000000000",
    "fixo_regional": "Regional Grande Florianópolis",
    "fixo_municipio": "420540 Florianópolis",
    "fixo_classificacao": "AGUARDANDO ANÁLISE",
    "fixo_situacao": "não se aplica",
    "fixo_envio_us": "sim",
    "fixo_fora_lista": "não",
    "fixo_tecnico_regional": "não",
}


def extrair_id_drive(link_ou_texto: str) -> str | None:
    """Extrai o ID de arquivo de um link do Google Drive, se houver."""
    if not link_ou_texto:
        return None
    texto = str(link_ou_texto).strip()
    padroes = [
        r"/file/d/([a-zA-Z0-9_-]+)",
        r"[?&]id=([a-zA-Z0-9_-]+)",
        r"/d/([a-zA-Z0-9_-]+)",
    ]
    for padrao in padroes:
        m = re.search(padrao, texto)
        if m:
            return m.group(1)
    return None


def baixar_anexo_drive(valor_coluna: str, prefixo: str) -> str | None:
    """Baixa arquivo do Google Drive via gdown e retorna o caminho local."""
    if not valor_coluna or str(valor_coluna).strip() == "":
        print(f"  [AVISO] Sem link para '{prefixo}'.")
        return None

    os.makedirs(PASTA_ANEXOS, exist_ok=True)
    file_id = extrair_id_drive(valor_coluna)
    destino = os.path.join(PASTA_ANEXOS, f"{prefixo}_arquivo")

    try:
        if file_id:
            url = f"https://drive.google.com/uc?id={file_id}"
            caminho = gdown.download(url=url, output=destino, quiet=False, fuzzy=True)
        else:
            caminho = gdown.download(
                url=str(valor_coluna).strip(), output=destino, quiet=False, fuzzy=True
            )
        print(f"  [OK] Anexo baixado ({prefixo}): {caminho}")
        return caminho
    except Exception as e:
        print(f"  [ERRO] Falha ao baixar '{prefixo}': {e}")
        return None


def ler_primeira_linha() -> dict:
    escopos = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    credenciais = Credentials.from_service_account_file(
        "credenciais.json", scopes=escopos
    )
    cliente = gspread.authorize(credenciais)
    planilha = cliente.open(NOME_PLANILHA_DRIVE).sheet1
    linhas = planilha.get_all_records()
    if not linhas:
        raise ValueError("A planilha não possui linhas de dados.")
    return linhas[0]


def preencher_campo_por_rotulo(pagina, rotulo: str, valor: str, limpar: bool = True):
    """Tenta localizar um campo de texto/data pelo rótulo visível e preencher."""
    if valor is None or str(valor).strip() == "":
        return
    try:
        campo = pagina.get_by_label(re.compile(re.escape(rotulo), re.I)).first
        campo.click(timeout=4000)
        if limpar:
            campo.fill("")
        campo.fill(str(valor))
        print(f"  [OK] Campo '{rotulo}' <- '{valor}'")
    except Exception as e:
        print(f"  [AJUSTAR SELETOR] Não encontrei automaticamente '{rotulo}': {e}")


def selecionar_lista_suspensa(pagina, rotulo: str, opcao: str):
    """Abre um seletor/dropdown pelo rótulo e tenta escolher a opção."""
    if opcao is None or str(opcao).strip() == "":
        return
    try:
        gatilho = pagina.get_by_label(re.compile(re.escape(rotulo), re.I)).first
        gatilho.click(timeout=4000)
        pagina.wait_for_timeout(300)
        # Se houver campo de busca aberto dentro do dropdown, tenta digitar
        ativo = pagina.locator(":focus")
        if ativo.count() > 0:
            try:
                ativo.fill(str(opcao), timeout=1500)
                pagina.wait_for_timeout(400)
            except Exception:
                pass
        pagina.get_by_role("option", name=re.compile(re.escape(str(opcao)), re.I)).first.click(
            timeout=4000
        )
        print(f"  [OK] Lista '{rotulo}' -> '{opcao}'")
    except Exception as e:
        print(f"  [AJUSTAR SELETOR] Lista '{rotulo}' ('{opcao}'): {e}")


def anexar_arquivo_por_rotulo(pagina, rotulo: str, caminho_arquivo: str | None):
    if not caminho_arquivo or not os.path.exists(caminho_arquivo):
        print(f"  [PULADO] Sem arquivo local para anexar em '{rotulo}'.")
        return
    try:
        alvo = pagina.get_by_label(re.compile(re.escape(rotulo), re.I)).first
        alvo.set_input_files(caminho_arquivo, timeout=5000)
        print(f"  [OK] Arquivo anexado em '{rotulo}': {caminho_arquivo}")
    except Exception as e:
        print(f"  [AJUSTAR SELETOR] Anexo '{rotulo}': {e}")


def main():
    print("1. Lendo 1ª linha da planilha no Google Drive...")
    dados = ler_primeira_linha()
    data_atual = datetime.now().strftime("%d/%m/%Y")
    print(f"   Data atual para notificação: {data_atual}")

    print("2. Baixando anexos do Google Drive (se houver)...")
    arq_prescricao = baixar_anexo_drive(
        dados.get(MAPA["col_prescricao"], ""), "prescricao_medica"
    )
    arq_caderneta = baixar_anexo_drive(
        dados.get(MAPA["col_caderneta"], ""), "caderneta_vacina"
    )

    print("3. Abrindo navegador (mantendo em inglês, sem tradução)...")
    with sync_playwright() as p:
        navegador = p.chromium.launch(
            headless=False,
            args=[
                "--disable-translate",
                "--lang=en-US",
            ],
        )
        contexto = navegador.new_context(locale="en-US")
        pagina = contexto.new_page()
        pagina.goto(URL_GODATA)

        print("\n=== PAUSA PARA PREPARAÇÃO ===")
        print("Faça login no Go.Data, confirme o agravo 'Solicitação de Imunobiológico Especial'")
        print("e deixe a tela pronta (ou já em Cases / Add). Quando estiver pronto, volte aqui.")
        input("Pressione ENTER para o robô iniciar o preenchimento da 1ª linha...")

        # Navegação inicial conforme mapeamento
        try:
            pagina.get_by_text(re.compile(r"^cases$", re.I)).first.click(timeout=4000)
            pagina.wait_for_timeout(500)
        except Exception:
            print("  [INFO] 'Cases' não clicado automaticamente (verifique se já está na tela).")

        try:
            pagina.get_by_role("button", name=re.compile(r"add", re.I)).first.click(timeout=4000)
            pagina.wait_for_timeout(800)
        except Exception:
            print("  [INFO] Botão 'Add' não clicado automaticamente.")

        # --- PESSOAL -> DETALHES ---
        print("\n--- Seção: Pessoal / Detalhes ---")
        preencher_campo_por_rotulo(pagina, "First name", dados.get(MAPA["col_nome"], ""))
        preencher_campo_por_rotulo(pagina, "Mother", dados.get(MAPA["col_mae"], ""))
        # Nome social e identificador do caso: não alterar / deixar em branco
        selecionar_lista_suspensa(pagina, "Gender", dados.get(MAPA["col_sexo"], ""))

        # --- PESSOAL -> ENDEREÇOS ---
        print("\n--- Seção: Pessoal / Endereços ---")
        selecionar_lista_suspensa(pagina, "Location", MAPA["fixo_local"])
        preencher_campo_por_rotulo(pagina, "Bairro", dados.get(MAPA["col_bairro"], ""))
        preencher_campo_por_rotulo(
            pagina, "Address", dados.get(MAPA["col_endereco"], "")
        )
        # Telefone e CEP: deixar em branco / não alterar

        # Avançar para Epidemiologia
        try:
            pagina.get_by_role("button", name=re.compile(r"next|próximo", re.I)).first.click(
                timeout=4000
            )
            pagina.wait_for_timeout(800)
        except Exception:
            print("  [INFO] Clique em 'Next' não executado automaticamente.")

        # --- EPIDEMIOLOGIA ---
        print("\n--- Seção: Epidemiologia ---")
        selecionar_lista_suspensa(
            pagina, "Classification", MAPA["fixo_classificacao"]
        )
        preencher_campo_por_rotulo(
            pagina, "Date of reporting", data_atual
        )
        selecionar_lista_suspensa(
            pagina, "Outcome", MAPA["fixo_situacao"]
        )

        # Avançar para Questionário
        try:
            pagina.get_by_role("button", name=re.compile(r"next|próximo", re.I)).first.click(
                timeout=4000
            )
            pagina.wait_for_timeout(800)
        except Exception:
            print("  [INFO] Clique em 'Next' para Questionário não executado automaticamente.")

        # --- QUESTIONÁRIO ---
        print("\n--- Seção: Questionário ---")
        preencher_campo_por_rotulo(
            pagina, "birth", dados.get(MAPA["col_nascimento"], "")
        )
        preencher_campo_por_rotulo(pagina, "CPF", MAPA["fixo_cpf"])
        selecionar_lista_suspensa(pagina, "regional", MAPA["fixo_regional"])
        selecionar_lista_suspensa(pagina, "município", MAPA["fixo_municipio"])
        selecionar_lista_suspensa(
            pagina, "unidade de saúde", dados.get(MAPA["col_unidade"], "")
        )
        selecionar_lista_suspensa(
            pagina, "enviado para a Unidade de Saúde", MAPA["fixo_envio_us"]
        )
        anexar_arquivo_por_rotulo(
            pagina, "prescrição médica", arq_prescricao
        )
        anexar_arquivo_por_rotulo(
            pagina, "caderneta de vacina", arq_caderneta
        )
        selecionar_lista_suspensa(
            pagina, "indicação clínica", dados.get(MAPA["col_indicacao"], "")
        )
        selecionar_lista_suspensa(
            pagina, "Imunobiológico", dados.get(MAPA["col_vacina"], "")
        )
        selecionar_lista_suspensa(
            pagina, "não está listado", MAPA["fixo_fora_lista"]
        )
        selecionar_lista_suspensa(
            pagina, "técnico(a) de uma Regional", MAPA["fixo_tecnico_regional"]
        )

        # Avançar e clicar em Criar caso (modo teste solicitado)
        try:
            pagina.get_by_role("button", name=re.compile(r"next|próximo", re.I)).first.click(
                timeout=4000
            )
            pagina.wait_for_timeout(800)
        except Exception:
            pass

        try:
            pagina.get_by_role(
                "button", name=re.compile(r"save|create|criar", re.I)
            ).last.click(timeout=4000)
            print("\n[OK] Clique em criar/salvar caso executado (modo teste).")
        except Exception as e:
            print(f"\n[AVISO] Não foi possível clicar automaticamente em criar caso: {e}")

        print("\nTeste concluído. A janela ficará aberta por 20 segundos para você conferir.")
        time.sleep(20)
        navegador.close()


if __name__ == "__main__":
    main()