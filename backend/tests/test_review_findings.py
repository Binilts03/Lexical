from types import SimpleNamespace

from app.application.review_findings import build_review_findings


def test_review_findings_flag_missing_secured_loan_security_disclosure() -> None:
    findings = build_review_findings(
        {
            "notes": {
                "note_5": {
                    "borrowings": [
                        {
                            "lender_name": "Bank Term Loan",
                            "security_status": "secured",
                            "amount_cy": 100000,
                        }
                    ]
                }
            },
            "statements": {},
        },
        [],
    )

    assert _codes(findings) == {"SECURED_LOAN_SECURITY_DISCLOSURE_MISSING"}
    assert findings[0]["category"] == "DISCLOSURE_COMPLETENESS"


def test_review_findings_flag_inventory_without_breakup() -> None:
    findings = build_review_findings(
        {
            "notes": {
                "note_15": {
                    "total_cy": 250000,
                    "inventory_breakup": {},
                }
            },
            "statements": {},
        },
        [],
    )

    assert _codes(findings) == {"INVENTORY_BREAKUP_MISSING"}


def test_review_findings_accept_nested_inventory_category_breakup() -> None:
    findings = build_review_findings(
        {
            "notes": {
                "note_15": {
                    "total_cy": -250000,
                    "inventory_breakup": {
                        "categories": {
                            "raw_materials": {"current_year": 250000, "previous_year": 0}
                        },
                        "total_cy": 250000,
                    },
                }
            },
            "statements": {},
        },
        [],
    )

    assert "INVENTORY_BREAKUP_MISSING" not in _codes(findings)


def test_review_findings_warn_on_credit_bank_without_reclassification() -> None:
    debit_bank = SimpleNamespace(
        ledger_name="HDFC Bank",
        icai_note="NOTE_17_CASH_AND_BANK",
        closing_balance=-50000,
    )
    credit_bank = SimpleNamespace(
        ledger_name="ICICI Overdraft",
        icai_note="NOTE_17_CASH_AND_BANK",
        closing_balance=50000,
    )

    debit_findings = build_review_findings({"notes": {}, "statements": {}}, [debit_bank])
    findings = build_review_findings({"notes": {}, "statements": {}}, [credit_bank])

    assert debit_findings == []
    assert _codes(findings) == {"BANK_NEGATIVE_BALANCE_REVIEW"}
    assert findings[0]["severity"] == "WARNING"
    assert "overdrawn" in findings[0]["message"].lower()
    assert "review classification" in findings[0]["action"].lower()


def test_review_findings_generate_analytical_review_movements() -> None:
    findings = build_review_findings(
        {
            "notes": {},
            "statements": {
                "profit_and_loss": {
                    "profit_loss_for_year_cy": 112000,
                    "profit_loss_for_year_py": 100000,
                },
                "cash_flow": {
                    "net_change_in_cash": -47000,
                    "net_change_in_cash_py": -100000,
                },
            },
        },
        [],
    )

    assert "NET_PROFIT_MOVEMENT" in _codes(findings)
    assert "CASH_FLOW_MOVEMENT" in _codes(findings)


def test_review_findings_flag_partner_drawings_exceeding_profit() -> None:
    findings = build_review_findings(
        {
            "notes": {
                "note_3": {
                    "note_3a": {
                        "partners": [
                            {
                                "name": "Partner A",
                                "drawings": 7200000,
                                "profit_share": 5400000,
                            }
                        ]
                    }
                }
            },
            "statements": {
                "profit_and_loss": {
                    "profit_loss_for_year_cy": 5400000,
                }
            },
        },
        [],
    )

    assert _codes(findings) == {"CAPITAL_EROSION_REVIEW"}


def _codes(findings: list[dict]) -> set[str]:
    return {finding["code"] for finding in findings}
