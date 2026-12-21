"""Motor de regras de negócio: agrupamento por CS e consolidação de doses (Planilha + D2)."""

from __future__ import annotations

from collections import defaultdict

from .config_manager import ConfigManager, derive_short_cs_name, normalize_text
from .models import BatchPlan, D2Record, PatientRow, SiesDoseItem


def canonical_cs_key(raw_cs: str, config: ConfigManager) -> str:
    """Agrupa variações de escrita do mesmo CS sob uma chave única legível."""
    mapping = config.find_cs_mapping(raw_cs)
    if mapping:
        return mapping.nome_planilha
    return derive_short_cs_name(raw_cs) or normalize_text(raw_cs)


def group_pending_by_cs(
    patients: list[PatientRow],
    d2_records: list[D2Record],
    config: ConfigManager,
) -> dict[str, dict[str, list]]:
    """
    Agrupa pacientes pendentes da planilha Google e registros D2 (com coluna CS) por CS.
    Registros D2 sem CS ficam separados e podem ser vinculados manualmente na interface.
    """
    grouped: dict[str, dict[str, list]] = {}

    def ensure_bucket(cs_label: str) -> dict[str, list]:
        if cs_label not in grouped:
            grouped[cs_label] = {"patients": [], "d2": []}
        return grouped[cs_label]

    for p in patients:
        if not p.has_pending:
            continue
        key = canonical_cs_key(p.cs, config)
        ensure_bucket(key)["patients"].append(p)

    for d2 in d2_records:
        if d2.cs.strip():
            key = canonical_cs_key(d2.cs, config)
            ensure_bucket(key)["d2"].append(d2)

    return dict(sorted(grouped.items(), key=lambda kv: kv[0]))


def build_batch_plan(
    cs_name: str,
    patients: list[PatientRow],
    d2_records: list[D2Record],
    config: ConfigManager,
    override_recipients: list[str] | None = None,
) -> BatchPlan:
    """
    Consolida todas as regras de negócio para 1 CS:
    - Planilha Google: apenas vacinas pendentes com status 'Autorizada' contam doses para o SIES.
      ('Negada' e 'Dose aplicada' entram no e-mail e recebem Nº da NOTA / X, mas NÃO somam dose no SIES.)
    - Relatório D2: todas as linhas selecionadas contam doses para o SIES (se a vacina exigir nota).
    - Filtra apenas vacinas marcadas como 'precisa_nota_sies = True' na tabela De/Para.
    - Se nenhuma vacina exigir nota no SIES -> requires_sies_note = False (marcador 'X' e e-mail sem nº de nota).
    """
    cs_map = config.find_cs_mapping(cs_name)
    sies_codigo = cs_map.sies_codigo if cs_map else ""
    sies_nome = cs_map.sies_nome if cs_map else ""
    recipients = (
        override_recipients
        if override_recipients is not None
        else (cs_map.email_list if cs_map else [])
    )

    warnings: list[str] = []
    unmapped_set: set[str] = set()

    # Acumulador por (sies_insumo, sies_unidade)
    acc: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"nome_exibicao": "", "qtd_planilha": 0, "qtd_d2": 0, "doses_por_frasco": 1}
    )

    selected_patients = [p for p in patients if p.selected and p.has_pending]
    selected_d2 = [d for d in d2_records if d.selected]

    for patient in selected_patients:
        for entry in patient.pending_vaccines:
            if not entry.is_autorizada:
                # Negada e Dose aplicada NÃO contam dose para nota do SIES
                continue
            vm = config.find_vaccine_mapping(entry.vacina)
            if not vm:
                unmapped_set.add(entry.vacina.strip())
                continue
            if not vm.precisa_nota_sies:
                continue
            if not vm.sies_insumo:
                warnings.append(
                    f"Vacina '{vm.nome_planilha}' está marcada para nota SIES, mas sem insumo SIES selecionado."
                )
                continue
            key = (vm.sies_insumo, vm.sies_unidade)
            acc[key]["nome_exibicao"] = vm.nome_planilha
            acc[key]["qtd_planilha"] += 1
            acc[key]["doses_por_frasco"] = vm.doses_por_frasco

    for d2 in selected_d2:
        vm = config.find_vaccine_mapping(d2.tipo_vacina)
        if not vm:
            unmapped_set.add(d2.tipo_vacina.strip())
            continue
        if not vm.precisa_nota_sies:
            continue
        if not vm.sies_insumo:
            warnings.append(
                f"Vacina D2 '{vm.nome_planilha}' está marcada para nota SIES, mas sem insumo SIES selecionado."
            )
            continue
        key = (vm.sies_insumo, vm.sies_unidade)
        acc[key]["nome_exibicao"] = vm.nome_planilha
        acc[key]["qtd_d2"] += 1
        acc[key]["doses_por_frasco"] = vm.doses_por_frasco

    sies_items: list[SiesDoseItem] = []
    for (insumo, unidade), info in sorted(acc.items(), key=lambda kv: kv[0][0]):
        item = SiesDoseItem(
            nome_exibicao=info["nome_exibicao"],
            sies_insumo=insumo,
            sies_unidade=unidade,
            qtd_planilha=info["qtd_planilha"],
            qtd_d2=info["qtd_d2"],
            doses_por_frasco=info["doses_por_frasco"],
        )
        sies_items.append(item)
        if item.doses_por_frasco > 1 and (item.qtd_total % item.doses_por_frasco != 0):
            warnings.append(
                f"Atenção: '{item.sies_insumo}' exige múltiplo de {item.doses_por_frasco} doses "
                f"(total calculado: {item.qtd_total} doses)."
            )

    unmapped_vaccines = sorted(unmapped_set)
    if unmapped_vaccines:
        warnings.append(
            "Vacina(s) sem regra cadastrada na aba Vacinas (De/Para): "
            + ", ".join(unmapped_vaccines)
            + ". Cadastre antes de emitir a nota para não omitir doses."
        )

    if sies_items and not sies_codigo:
        warnings.append(
            f"O CS '{cs_name}' não possui código SIES vinculado na aba Unidades/CSs."
        )

    if not recipients:
        warnings.append(
            f"O CS '{cs_name}' ainda não possui e-mail de destino cadastrado."
        )

    if not selected_patients and not selected_d2:
        warnings.append("Nenhum paciente da planilha ou registro D2 selecionado para este CS.")

    return BatchPlan(
        cs_name=cs_name,
        sies_codigo=sies_codigo,
        sies_nome=sies_nome,
        recipients=recipients,
        patients=selected_patients,
        d2_records=selected_d2,
        sies_items=sies_items,
        warnings=warnings,
        unmapped_vaccines=unmapped_vaccines,
    )
