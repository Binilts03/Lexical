from app.domain.msme import MsmeCriteria, determine_msme_status


def test_msme_requires_all_five_icai_conditions() -> None:
    determination = determine_msme_status(
        MsmeCriteria(
            securities_not_listed=True,
            not_bank_fi_insurance=True,
            turnover_crore=249.99,
            borrowings_crore=50.0,
            not_holding_subsidiary_of_non_msme=True,
        )
    )

    assert determination.is_msme is True
    assert determination.non_applicable_standards == {"AS3", "AS17", "AS20", "AS24"}


def test_large_entity_when_any_msme_condition_fails() -> None:
    determination = determine_msme_status(
        MsmeCriteria(
            securities_not_listed=True,
            not_bank_fi_insurance=True,
            turnover_crore=250.01,
            borrowings_crore=40,
            not_holding_subsidiary_of_non_msme=True,
        )
    )

    assert determination.is_msme is False
    assert determination.entity_category == "LARGE"
    assert determination.non_applicable_standards == set()


def test_as18_as28_exemption_has_lower_thresholds_than_msme_status() -> None:
    small_msme = determine_msme_status(
        MsmeCriteria(
            True,
            True,
            turnover_crore=50,
            borrowings_crore=10,
            not_holding_subsidiary_of_non_msme=True,
        )
    )
    larger_msme = determine_msme_status(
        MsmeCriteria(
            True,
            True,
            turnover_crore=75,
            borrowings_crore=10,
            not_holding_subsidiary_of_non_msme=True,
        )
    )

    assert small_msme.as18_as28_exempt is True
    assert {"AS18", "AS28"}.issubset(small_msme.non_applicable_standards)
    assert larger_msme.is_msme is True
    assert larger_msme.as18_as28_exempt is False
    assert "AS18" not in larger_msme.non_applicable_standards
