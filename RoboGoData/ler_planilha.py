import gspread
from google.oauth2.service_account import Credentials

escopos = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

credenciais = Credentials.from_service_account_file("credenciais.json", scopes=escopos)
cliente = gspread.authorize(credenciais)

# Substitua pelo nome exato da planilha no Google Drive
planilha = cliente.open("RIE 2027").sheet1

linhas = planilha.get_all_records()
print(f"Total de linhas encontradas: {len(linhas)}")

if linhas:
    print("Colunas encontradas:", list(linhas[0].keys()))
    print("Primeira linha de dados:", linhas[0])