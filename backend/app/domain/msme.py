from dataclasses import dataclass
from typing import Literal

EntityCategory = Literal["MSME", "LARGE"]


@dataclass(frozen=True)
class MsmeCriteria:
    securities_not_listed: bool
    not_bank_fi_insurance: bool
    turnover_crore: float
    borrowings_crore: float
    not_holding_subsidiary_of_non_msme: bool


@dataclass(frozen=True)
class MsmeDetermination:
    is_msme: bool
    entity_category: EntityCategory
    as18_as28_exempt: bool
    non_applicable_standards: set[str]
    partial_relaxations: set[str]


def determine_msme_status(criteria: MsmeCriteria) -> MsmeDetermination:
    is_msme = (
        criteria.securities_not_listed
        and criteria.not_bank_fi_insurance
        and criteria.turnover_crore <= 250
        and criteria.borrowings_crore <= 50
        and criteria.not_holding_subsidiary_of_non_msme
    )

    if not is_msme:
        return MsmeDetermination(
            is_msme=False,
            entity_category="LARGE",
            as18_as28_exempt=False,
            non_applicable_standards=set(),
            partial_relaxations=set(),
        )

    as18_as28_exempt = (
        criteria.turnover_crore <= 50
        and criteria.borrowings_crore <= 10
        and criteria.not_holding_subsidiary_of_non_msme
    )
    non_applicable = {"AS3", "AS17", "AS20", "AS24"}
    if as18_as28_exempt:
        non_applicable.update({"AS18", "AS28"})

    return MsmeDetermination(
        is_msme=True,
        entity_category="MSME",
        as18_as28_exempt=as18_as28_exempt,
        non_applicable_standards=non_applicable,
        partial_relaxations={
            "AS10_PARA_87",
            "AS11_PARA_44",
            "AS15_SIMPLIFIED_METHOD",
            "AS19_DISCLOSURES",
            "AS22_OPTIONAL_DEFERRED_TAX",
            "AS26_REDUCED_DISCLOSURE",
            "AS29_PARAS_66_67",
        },
    )
