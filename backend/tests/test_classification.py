from app.domain.classification import LedgerRow, classify_ledger, classify_trial_balance


def test_tally_positive_balance_is_credit_and_maps_capital_account() -> None:
    row = LedgerRow(
        ledger_name="Capital Account - A",
        parent_group="Capital Account",
        primary_group="Capital Account",
        closing_balance=125000.0,
    )

    result = classify_ledger(row)

    assert result.icai_note == "NOTE_3A_CAPITAL"
    assert result.balance_nature == "CREDIT"
    assert result.confidence == "HIGH"
    assert result.classification_source == "TALLY_GROUP"


def test_tally_negative_balance_is_debit_and_maps_bank_accounts_to_cash_note() -> None:
    row = LedgerRow(
        ledger_name="HDFC Current Account",
        parent_group="Bank Accounts",
        primary_group="Current Assets",
        closing_balance=-80000.0,
    )

    result = classify_ledger(row)

    assert result.icai_note == "NOTE_17_CASH_AND_BANK"
    assert result.balance_nature == "DEBIT"
    assert result.confidence == "HIGH"


def test_partner_current_account_abbreviation_maps_to_note_3b() -> None:
    result = classify_ledger(
        LedgerRow(
            ledger_name="PARTNER A (CURRENT) A/C",
            parent_group="Partners Current A/c",
            primary_group="Partners Current A/c",
            closing_balance=250000.0,
        )
    )

    assert result.icai_note == "NOTE_3B_CURRENT"
    assert result.confirmed is True
    assert result.confidence == "HIGH"


def test_partner_current_ledger_refines_capital_parent_group() -> None:
    result = classify_ledger(
        LedgerRow(
            ledger_name="Partners Current Account",
            parent_group="Capital Account",
            primary_group="Capital Account",
            closing_balance=125000,
            source_channel="TALLY_XML",
        )
    )

    assert result.icai_note == "NOTE_3B_CURRENT"
    assert result.classification_source == "KEYWORD"
    assert result.confirmed is False


def test_unmapped_ledger_is_preserved_for_user_review() -> None:
    row = LedgerRow(
        ledger_name="Founder suspense",
        parent_group="Custom Group",
        primary_group="Custom Group",
        closing_balance=5000.0,
    )

    result = classify_ledger(row)

    assert result.icai_note == "UNCLASSIFIED"
    assert result.confidence == "LOW"
    assert result.confirmed is False
    assert "review" in result.reason.lower()


def test_keyword_fallback_maps_common_ledger_names_when_group_data_is_missing() -> None:
    rows = [
        LedgerRow("Salaries and wages", None, None, -70000),
        LedgerRow("Bank Account", None, None, -250000),
        LedgerRow("Trade Debtors - Metro Stores", None, None, -140000),
        LedgerRow("GST Payable", None, None, 20000),
    ]

    summary = classify_trial_balance(rows)

    actual_mappings = [
        (row.icai_note, row.classification_source, row.confirmed) for row in summary.mappings
    ]
    assert actual_mappings == [
        ("NOTE_23_EMPLOYEE_BENEFITS", "KEYWORD", False),
        ("NOTE_17_CASH_AND_BANK", "KEYWORD", False),
        ("NOTE_16_TRADE_RECEIVABLES", "KEYWORD", False),
        ("NOTE_10_OTHER_CURRENT_LIABILITIES", "KEYWORD", False),
    ]
    assert summary.unclassified_balance == 0


def test_specific_ledger_keyword_beats_ambiguous_tally_report_group() -> None:
    result = classify_ledger(
        LedgerRow("CONSTRUCTION EXPENSES", "Current Assets", "Current Assets", -2525641.52)
    )

    assert result.icai_note == "NOTE_11_CWIP"
    assert result.classification_source == "KEYWORD"
    assert result.confirmed is False
    assert result.confidence == "MEDIUM"


def test_trial_balance_ledger_names_are_not_fabricated_as_manual_confirmations() -> None:
    rows = [
        LedgerRow("Opening Stock", "Current Assets", None, -5225690, source_channel="TALLY_XML"),
        LedgerRow("Wages", "Direct Expenses", None, -25105439, source_channel="TALLY_XML"),
        LedgerRow(
            "Depreciation",
            "Indirect Expenses",
            None,
            -12250170.72,
            source_channel="TALLY_XML",
        ),
        LedgerRow(
            "Purchase of Granite Rubble",
            "Purchase Accounts",
            None,
            -44507.56,
            source_channel="TALLY_XML",
        ),
    ]

    mappings = classify_trial_balance(rows).mappings

    assert [(row.icai_note, row.classification_source, row.confirmed) for row in mappings] == [
        ("NOTE_15_INVENTORIES", "KEYWORD", False),
        ("NOTE_23_EMPLOYEE_BENEFITS", "KEYWORD", False),
        ("NOTE_25_DEPRECIATION_AND_AMORTIZATION", "KEYWORD", False),
        ("NOTE_21_OR_26_PURCHASES_REVIEW", "KEYWORD", False),
    ]


def test_asset_keywords_do_not_override_indirect_expense_context() -> None:
    rows = [
        LedgerRow(
            "Bank Charges",
            "Indirect Expenses",
            None,
            -408762.10,
            source_channel="TALLY_XML",
        ),
        LedgerRow(
            "Vehicle Maintenance",
            "Indirect Expenses",
            None,
            -2880615.88,
            source_channel="TALLY_XML",
        ),
        LedgerRow("Vehicle Tax", "Indirect Expenses", None, -201397, source_channel="TALLY_XML"),
    ]

    mappings = classify_trial_balance(rows).mappings

    assert [(row.icai_note, row.classification_source, row.confirmed) for row in mappings] == [
        ("NOTE_26_OTHER_EXPENSES", "TALLY_GROUP", True),
        ("NOTE_26_OTHER_EXPENSES", "TALLY_GROUP", True),
        ("NOTE_26_OTHER_EXPENSES", "TALLY_GROUP", True),
    ]


def test_specific_tally_group_name_beats_generic_report_parent_group() -> None:
    result = classify_ledger(
        LedgerRow(
            "Cash-in-Hand",
            "Current Assets",
            "Current Assets",
            -178773.90,
            source_channel="TALLY_XML",
        )
    )

    assert result.icai_note == "NOTE_17_CASH_AND_BANK"
    assert result.classification_source == "TALLY_GROUP"
    assert result.confirmed is True


def test_unknown_ledger_without_tally_group_context_stays_unclassified_for_user() -> None:
    result = classify_ledger(LedgerRow("SOME UNKNOWN EXPENSE", None, None, -2525641.52))

    assert result.icai_note == "UNCLASSIFIED"
    assert result.classification_source == "UNCLASSIFIED"
    assert result.confirmed is False


def test_trial_balance_summary_tracks_unclassified_balance() -> None:
    summary = classify_trial_balance(
        [
            LedgerRow("Sales", "Sales Accounts", "Sales Accounts", 250000.0),
            LedgerRow("Mystery", "Custom Group", "Custom Group", -1200.0),
        ]
    )

    assert len(summary.mappings) == 2
    assert summary.unclassified_balance == -1200.0


def test_official_tally_trial_balance_report_rows_classify_by_report_group_name() -> None:
    rows = [
        LedgerRow("Current Liabilities", None, None, 1526292, source_channel="TALLY_XML"),
        LedgerRow("Current Assets", None, None, -43092, source_channel="TALLY_XML"),
        LedgerRow("Sales Accounts", None, None, 36000, source_channel="TALLY_XML"),
        LedgerRow("Purchase Accounts", None, None, -1521000, source_channel="TALLY_XML"),
        LedgerRow("Indirect Expenses", None, None, 1800, source_channel="TALLY_XML"),
    ]

    summary = classify_trial_balance(rows)

    assert [(row.ledger_name, row.icai_note) for row in summary.mappings] == [
        ("Current Liabilities", "NOTE_10_OR_8_CURRENT_LIABILITY_REVIEW"),
        ("Current Assets", "NOTE_13_OR_18_OTHER_CURRENT_ASSET_REVIEW"),
        ("Sales Accounts", "NOTE_19_REVENUE_FROM_OPERATIONS"),
        ("Purchase Accounts", "NOTE_21_OR_26_PURCHASES_REVIEW"),
        ("Indirect Expenses", "NOTE_26_OTHER_EXPENSES"),
    ]
    assert summary.unclassified_balance == 0


def test_current_liability_report_group_is_not_reclassified_as_an_expense() -> None:
    for ledger_name in ("Salary Payable", "Interest Payable", "Rent Payable"):
        result = classify_ledger(
            LedgerRow(
                ledger_name,
                "Current Liabilities",
                None,
                1000,
                source_channel="TALLY_XML",
            )
        )

        assert result.icai_note == "NOTE_10_OR_8_CURRENT_LIABILITY_REVIEW"
        assert result.confirmed is False


def test_secured_loans_require_user_review_for_terms_and_current_maturity() -> None:
    result = classify_ledger(LedgerRow("Bank Term Loan", "Secured Loans", "Loans", 500000.0))

    assert result.icai_note == "NOTE_5_LT_BORROWINGS"
    assert result.confirmed is False
    assert result.confidence == "MEDIUM"


def test_zoho_account_type_mapping_marks_ambiguous_types_for_review() -> None:
    result = classify_ledger(
        LedgerRow(
            "Other Current Asset",
            parent_group=None,
            primary_group=None,
            closing_balance=-1000,
            source_account_type="other_current_asset",
            source_channel="ZOHO_API",
        )
    )

    assert result.icai_note == "NOTE_13_OR_18_OTHER_CURRENT_ASSET_REVIEW"
    assert result.classification_source == "ZOHO_ACCOUNT_TYPE"
    assert result.confidence == "LOW"
    assert result.confirmed is False


def test_keyword_rent_does_not_match_partner_current_account() -> None:
    result = classify_ledger(
        LedgerRow(
            ledger_name="Partner Current Account",
            parent_group=None,
            primary_group=None,
            closing_balance=1000.0,
        )
    )

    assert result.icai_note != "NOTE_26_OTHER_EXPENSES"


def test_loans_liability_group_maps_to_borrowings_review() -> None:
    result = classify_ledger(
        LedgerRow(
            ledger_name="Term Loan - HDFC",
            parent_group="Loans (Liability)",
            primary_group="Loans (Liability)",
            closing_balance=50000.0,
        )
    )

    assert result.icai_note == "NOTE_5_BORROWINGS"
    assert result.confirmed is False


def test_misc_expenses_asset_group_maps_to_other_current_assets() -> None:
    result = classify_ledger(
        LedgerRow(
            ledger_name="Preliminary Expenses",
            parent_group="Misc. Expenses (ASSET)",
            primary_group="Misc. Expenses (ASSET)",
            closing_balance=-5000.0,
        )
    )

    assert result.icai_note == "NOTE_18_OTHER_CURRENT_ASSETS"


def test_ledger_name_group_fallback_applies_to_nce_and_excel_channels() -> None:
    for channel in ("TALLY_XML", "TALLY_NCE_XML", "EXCEL_CSV"):
        result = classify_ledger(
            LedgerRow(
                ledger_name="Fixed Assets",
                parent_group=None,
                primary_group=None,
                closing_balance=-1000.0,
                source_channel=channel,
            )
        )
        assert result.icai_note == "NOTE_11_PPE", channel
