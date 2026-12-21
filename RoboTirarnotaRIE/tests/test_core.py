"""Testes automatizados das regras de negócio do RoboTirarnotaRIE."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from src.batch_planner import build_batch_plan, group_pending_by_cs
from src.config_manager import ConfigManager
from src.d2_loader import load_d2_file
from src.email_service import build_email_html
from src.models import D2Record
from src.sheets_service import build_sheet_updates, parse_sheet_rows
from src.sies_bot import (
    extract_boleto_url_from_onclick,
    extract_nfm_number,
    extract_pedido_info,
)


SAMPLE_HEADERS = [
    "Carimbo de data/hora",
    "Nome do paciente",
    "Data de nascimento",
    "CS responsável pela solicitação",
    "EVOLUÍDO",
    "Feito por",
    "VACINA 1",
    "DOSE",
    "STATUS DA VACINA",
    "Nº da NOTA",
    "VACINA 2",
    "DOSE",
    "STATUS DA VACINA",
    "Nº da NOTA",
    "VACINA 3",
    "DOSE",
    "STATUS DA VACINA",
    "Nº da NOTA",
]


class TestRoboCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        # Copia catálogo real do SIES para o diretório temporário de teste
        src_cat = Path(__file__).resolve().parent.parent / "data" / "sies_catalogo.json"
        dst_cat = tmp_path / "data" / "sies_catalogo.json"
        dst_cat.parent.mkdir(parents=True, exist_ok=True)
        dst_cat.write_text(src_cat.read_text(encoding="utf-8"), encoding="utf-8")
        self.cfg = ConfigManager(base_dir=tmp_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_and_plan_with_sies_and_d2(self) -> None:
        rows = [
            SAMPLE_HEADERS,
            # CENTRO: Hep A (Autorizada -> SIES) + HPV (Dose aplicada -> NÃO conta SIES, recebe nota)
            ["23/10/2026", "PACIENTE EXEMPLO 1", "26/07/1995", "CENTRO", "TRUE", "Operador A", "Hep A", "D1", "Autorizada", "", "HPV", "D1", "Dose aplicada", ""],
            # CENTRO: Pneumo 20 (Autorizada -> já tem no CS, NÃO conta SIES, recebe nota)
            ["01/10/2026", "PACIENTE EXEMPLO 2", "11/02/1959", "CENTRO", "TRUE", "Operador B", "Pneumo 20", "DU", "Autorizada", ""],
            # CENTRO: já enviada anteriormente -> ignorada!
            ["24/09/2026", "PACIENTE ANTIGO", "01/01/1980", "CENTRO", "TRUE", "Operador B", "Hep A", "D1", "Dose enviada", "31105409"],
            # CENTRO: não evoluída -> ignorada!
            ["25/10/2026", "NAO EVOLUIDO", "01/01/1990", "CENTRO", "FALSE", "Operador A", "Hep A", "D1", "Autorizada", ""],
            # NOVO CONTINENTE: apenas Negada -> sem nota SIES (marcador X)
            ["23/10/2026", "PACIENTE EXEMPLO 3", "28/07/2021", "NOVO CONTINENTE", "TRUE", "Operador C", "Pneumo 20", "DU", "Negada", ""],
        ]
        patients = parse_sheet_rows(rows)
        d2 = [
            D2Record(
                paciente="PACIENTE D2 EXEMPLO",
                data_nascimento="17/12/1984",
                tipo_vacina="VACINA HEPATITE A ADULTO",
                data_aplicacao="28/05/2026",
                dose="1ª Dose",
                cs="CENTRO",
            )
        ]

        grouped = group_pending_by_cs(patients, d2, self.cfg)
        self.assertIn("CENTRO", grouped)
        self.assertIn("NOVO CONTINENTE", grouped)
        self.assertEqual(len(grouped["CENTRO"]["patients"]), 2)
        self.assertEqual(len(grouped["CENTRO"]["d2"]), 1)

        # Plano do CENTRO: 1 Hep A (planilha) + 1 Hep A (D2) = 2 doses SIES
        plan_centro = build_batch_plan(
            "CENTRO", grouped["CENTRO"]["patients"], grouped["CENTRO"]["d2"], self.cfg
        )
        self.assertTrue(plan_centro.requires_sies_note)
        self.assertEqual(plan_centro.sies_codigo, "24284")
        self.assertEqual(len(plan_centro.sies_items), 1)
        self.assertEqual(plan_centro.sies_items[0].sies_insumo, "VACINA HEPATITE A ADULTO - 01 DOSE")
        self.assertEqual(plan_centro.sies_items[0].qtd_planilha, 1)
        self.assertEqual(plan_centro.sies_items[0].qtd_d2, 1)
        self.assertEqual(plan_centro.sies_items[0].qtd_total, 2)

        # Plano de NOVO CONTINENTE: sem nota SIES -> fluxo X
        plan_nc = build_batch_plan(
            "NOVO CONTINENTE", grouped["NOVO CONTINENTE"]["patients"], [], self.cfg
        )
        self.assertFalse(plan_nc.requires_sies_note)
        self.assertEqual(plan_nc.total_doses_sies, 0)

        # Atualização da planilha para CENTRO com nota 31504731:
        updates = build_sheet_updates(plan_centro.patients, "31504731")
        update_map = {u["range"]: u["values"][0][0] for u in updates}
        # Linha 2 (LUCAS): J2 = nota, I2 = Dose enviada, N2 = nota, M2 NÃO muda (Dose aplicada)
        self.assertEqual(update_map["J2"], "31504731")
        self.assertEqual(update_map["I2"], "Dose enviada")
        self.assertEqual(update_map["N2"], "31504731")
        self.assertNotIn("M2", update_map)
        # Linha 3 (ANA): J3 = nota, I3 = Dose enviada
        self.assertEqual(update_map["J3"], "31504731")
        self.assertEqual(update_map["I3"], "Dose enviada")

        # Atualização da planilha para NOVO CONTINENTE (Negada -> só grava X em J6, mantém Negada)
        updates_nc = build_sheet_updates(plan_nc.patients, "X")
        update_map_nc = {u["range"]: u["values"][0][0] for u in updates_nc}
        self.assertEqual(update_map_nc["J6"], "X")
        self.assertNotIn("I6", update_map_nc)

    def test_email_html_with_and_without_note_and_d2(self) -> None:
        rows = [
            SAMPLE_HEADERS,
            ["23/10/2026", "PACIENTE EXEMPLO 4", "01/10/2022", "AGRONOMICA", "TRUE", "Operador C", "Pneumo 20", "DU", "Negada", ""],
            ["23/10/2026", "PACIENTE EXEMPLO 5", "16/03/1986", "AGRONOMICA", "TRUE", "Operador A", "Hep A", "D1", "Autorizada", ""],
        ]
        patients = parse_sheet_rows(rows)
        d2 = [
            D2Record("PACIENTE D2 EXEMPLO", "17/12/1984", "VACINA HEPATITE A ADULTO", "28/05/2026", "1ª Dose", "AGRONOMICA")
        ]
        plan = build_batch_plan("AGRONOMICA", patients, d2, self.cfg)

        html_with_note = build_email_html(
            plan, "31111618", self.cfg.data["email"], now=datetime(2026, 12, 9, 14, 0)
        )
        self.assertIn("Boa tarde.", html_with_note)
        self.assertIn("nota nº: <strong>31111618</strong>", html_with_note)
        self.assertIn("background-color:#f4cccc;", html_with_note)
        self.assertIn("D2:", html_with_note)
        self.assertIn("PACIENTE D2 EXEMPLO", html_with_note)

        html_no_note = build_email_html(
            plan, "X", self.cfg.data["email"], now=datetime(2026, 12, 9, 9, 0)
        )
        self.assertIn("Bom dia.", html_no_note)
        self.assertNotIn("nota nº:", html_no_note)

    def test_d2_csv_loader(self) -> None:
        csv_file = Path(self.tmp.name) / "d2_celk.csv"
        csv_file.write_text(
            "Paciente;Data Nascimento;Tipo de Vacina;Data da aplicação;Dose;Unidade\n"
            "PACIENTE D2 EXEMPLO;17/12/1984;VACINA HEPATITE A ADULTO;28/05/2026;1ª Dose;AGRONOMICA\n",
            encoding="utf-8",
        )
        records, has_cs, _ = load_d2_file(csv_file)
        self.assertTrue(has_cs)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].paciente, "PACIENTE D2 EXEMPLO")
        self.assertEqual(records[0].cs, "AGRONOMICA")

    def test_sies_parsers(self) -> None:
        ped_text = "PEDIDO EXTERNO EFETUADO COM SUCESSO\nNúmero do Pedido: 13902926\nData do Pedido: 09/12/2026 17:33:15"
        self.assertEqual(extract_pedido_info(ped_text), ("13902926", "09/12/2026 17:33:15"))

        nfm_text = "NOTA DE FORNECIMENTO GRAVADA COM SUCESSO\nNúmero da NFM: 31504731\nData: 09/12/2026 17:00:02"
        self.assertEqual(extract_nfm_number(nfm_text), "31504731")

        onclick = "javascript:abrejanela('boletonfm.asp?cd_nfm=31504731&pesquisa=1', 'boletonfm', '', false)"
        self.assertEqual(
            extract_boleto_url_from_onclick(onclick),
            "http://sies.saude.gov.br/boletonfm.asp?cd_nfm=31504731&pesquisa=1",
        )


if __name__ == "__main__":
    unittest.main()
