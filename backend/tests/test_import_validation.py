import pytest

from app.domain.import_validation import (
    ImportValidationError,
    TrialBalanceInputRow,
    validate_trial_balance_import,
)


def test_debit_credit_trial_balance_converts_to_tally_sign_convention() -> None:
    result = validate_trial_balance_import(
        [
            TrialBalanceInputRow("Cash", parent_group="Cash-in-Hand", debit=1000, credit=None),
            TrialBalanceInputRow(
                "Capital",
                parent_group="Capital Account",
                debit=None,
                credit=1000,
            ),
        ]
    )

    assert [row.ledger_name for row in result.rows] == ["Cash", "Capital"]
    assert result.rows[0].closing_balance == -1000
    assert result.rows[1].closing_balance == 1000
    assert result.issues == []


def test_import_blocks_when_trial_balance_does_not_tally() -> None:
    with pytest.raises(ImportValidationError) as exc:
        validate_trial_balance_import(
            [
                TrialBalanceInputRow("Cash", debit=1000),
                TrialBalanceInputRow("Capital", credit=900),
            ]
        )

    assert exc.value.code == "TRIAL_BALANCE_NOT_TALLY"
    assert exc.value.severity == "HARD_BLOCK"
    assert exc.value.difference == 100


def test_import_blocks_zero_rows_and_blank_ledger_names() -> None:
    with pytest.raises(ImportValidationError) as empty_exc:
        validate_trial_balance_import([])

    assert empty_exc.value.code == "ZERO_ROW_IMPORT"

    with pytest.raises(ImportValidationError) as blank_exc:
        validate_trial_balance_import([TrialBalanceInputRow("", debit=10, credit=10)])

    assert blank_exc.value.code == "BLANK_LEDGER_NAME"


def test_import_blocks_negative_debit_or_credit_amounts() -> None:
    with pytest.raises(ImportValidationError) as exc:
        validate_trial_balance_import([TrialBalanceInputRow("Cash", debit=-100)])

    assert exc.value.code == "NEGATIVE_DEBIT_CREDIT_AMOUNT"


def test_signed_balance_import_requires_and_applies_user_convention() -> None:
    with pytest.raises(ImportValidationError, match="positive values represent"):
        validate_trial_balance_import([TrialBalanceInputRow("Cash", closing_balance=1000)])

    debit_positive = validate_trial_balance_import(
        [TrialBalanceInputRow("Cash", closing_balance=1000)],
        positive_values_represent="DEBIT",
        require_tally_check=False,
    )
    credit_positive = validate_trial_balance_import(
        [TrialBalanceInputRow("Capital", closing_balance=1000)],
        positive_values_represent="CREDIT",
        require_tally_check=False,
    )

    assert debit_positive.rows[0].closing_balance == -1000
    assert credit_positive.rows[0].closing_balance == 1000


def test_duplicate_ledgers_are_merged_with_warning() -> None:
    result = validate_trial_balance_import(
        [
            TrialBalanceInputRow("Sales", parent_group="Sales Accounts", credit=600),
            TrialBalanceInputRow(" sales ", parent_group="Sales Accounts", credit=400),
            TrialBalanceInputRow("Cash", parent_group="Cash-in-Hand", debit=1000),
        ]
    )

    assert [row.ledger_name for row in result.rows] == ["Sales", "Cash"]
    assert result.rows[0].closing_balance == 1000
    assert result.issues[0].code == "DUPLICATE_LEDGER_MERGED"
