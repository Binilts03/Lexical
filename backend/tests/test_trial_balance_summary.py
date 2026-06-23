from app.domain.trial_balance_summary import trial_balance_summary


def test_trial_balance_summary_reports_tallied_debit_and_credit_totals() -> None:
    summary = trial_balance_summary([-1000, 250, 750])

    assert summary == {
        "debit_total_cy": 1000.0,
        "credit_total_cy": 1000.0,
        "difference_cy": 0.0,
        "is_tallied": True,
        "ledger_count": 3,
        "source_channel": None,
        "primary_file_name": None,
        "primary_file_sha256": None,
    }


def test_trial_balance_summary_reports_difference_from_signed_balances() -> None:
    summary = trial_balance_summary([-1000, 900])

    assert summary["debit_total_cy"] == 1000.0
    assert summary["credit_total_cy"] == 900.0
    assert summary["difference_cy"] == 100.0
    assert summary["is_tallied"] is False
