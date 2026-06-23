from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from openpyxl.styles import Alignment, Font
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet


def write_official_workbook_note_sections(workbook: Workbook, canonical_notes: dict) -> None:
    """Fill official ICAI workbook note rows that have explicit template positions."""
    write_official_notes_4_to_6_sections(workbook["Notes to BS 4 to 6"], canonical_notes)
    write_official_notes_7_to_10_sections(workbook["Notes to BS 7 to 10"], canonical_notes)
    write_official_note_11_section(workbook["Notes to BS 11"], canonical_notes["note_11"])
    write_official_notes_12_to_18_sections(
        workbook["Notes to BS 12 to 18"],
        canonical_notes,
    )
    write_official_pl_note_sections(workbook["Notes to P & L 19 to 26"], canonical_notes)
    write_additional_disclosure_notes_sheet(workbook, canonical_notes)


def write_additional_disclosure_notes_sheet(workbook: Workbook, canonical_notes: dict) -> None:
    """Append client-facing disclosure notes that the ICAI template adds after Note 26."""
    sheet_name = "Notes 27 to 30"
    if sheet_name in workbook.sheetnames:
        del workbook[sheet_name]
    if not _has_additional_disclosure_notes(canonical_notes):
        return
    sheet = workbook.create_sheet(sheet_name)
    _write_additional_disclosure_notes(sheet, canonical_notes)


def _has_additional_disclosure_notes(canonical_notes: dict) -> bool:
    return any(
        (
            _is_applicable(
                canonical_notes.get("note_27", {}).get("contingent_liabilities_details")
            ),
            _is_applicable(canonical_notes.get("note_28", {}).get("related_party_details")),
            _is_applicable(
                canonical_notes.get("note_29", {}).get("events_after_reporting_period")
            ),
            _is_applicable(canonical_notes.get("note_30", {}).get("segment_information")),
        )
    )


def _is_applicable(value: object) -> bool:
    return isinstance(value, Mapping) and bool(value.get("applicable"))


def _write_additional_disclosure_notes(sheet: Worksheet, canonical_notes: dict) -> None:
    sheet["A1"] = "Additional Notes forming part of the Financial Statements"
    sheet["A1"].font = Font(bold=True, size=13)
    row = 3
    row = _write_note_27_disclosure(sheet, row, canonical_notes.get("note_27", {}))
    row = _write_note_28_disclosure(sheet, row, canonical_notes.get("note_28", {}))
    row = _write_note_29_disclosure(sheet, row, canonical_notes.get("note_29", {}))
    _write_note_30_disclosure(sheet, row, canonical_notes.get("note_30", {}))
    for column in ("A", "B", "C", "D", "E"):
        sheet.column_dimensions[column].width = 28
    for row_cells in sheet.iter_rows():
        for cell in row_cells:
            cell.alignment = Alignment(wrap_text=True, vertical="top")


def _write_note_heading(sheet: Worksheet, row: int, note_number: int, title: str) -> int:
    sheet.cell(row=row, column=1, value=f"Note - {note_number} {title}")
    sheet.cell(row=row, column=1).font = Font(bold=True)
    return row + 1


def _write_table_header(sheet: Worksheet, row: int, headers: tuple[str, ...]) -> int:
    for column, header in enumerate(headers, start=1):
        sheet.cell(row=row, column=column, value=header)
        sheet.cell(row=row, column=column).font = Font(bold=True)
    return row + 1


def _write_amount_rows(
    sheet: Worksheet,
    row: int,
    *,
    category: str,
    rows: object,
) -> int:
    if not isinstance(rows, list) or not rows:
        return row
    for item in rows:
        if not isinstance(item, Mapping):
            continue
        sheet.cell(row=row, column=1, value=category)
        sheet.cell(row=row, column=2, value=item.get("description"))
        sheet.cell(row=row, column=3, value=_amount(item.get("amount_cy")))
        sheet.cell(row=row, column=4, value=_optional_amount(item.get("amount_py")) or 0)
        row += 1
    return row


def _write_note_27_disclosure(sheet: Worksheet, row: int, note_27: dict) -> int:
    details = note_27.get("contingent_liabilities_details", {})
    if not _is_applicable(details):
        return row
    row = _write_note_heading(sheet, row, 27, note_27["title"])
    if details.get("no_items"):
        sheet.cell(
            row=row,
            column=1,
            value="No contingent liabilities or commitments have been identified.",
        )
        return row + 3
    row = _write_table_header(
        sheet,
        row,
        ("Category", "Particulars", "Current year", "Previous year"),
    )
    for key, label in (
        ("claims_not_acknowledged", "Claims against the entity not acknowledged as debts"),
        ("guarantees_given", "Guarantees given"),
        ("other_contingent_liabilities", "Other contingent liabilities"),
        ("capital_commitments", "Capital commitments"),
        ("other_commitments", "Other commitments"),
    ):
        row = _write_amount_rows(sheet, row, category=label, rows=details.get(key))
    return row + 2


def _write_note_28_disclosure(sheet: Worksheet, row: int, note_28: dict) -> int:
    details = note_28.get("related_party_details", {})
    if not _is_applicable(details):
        return row
    row = _write_note_heading(sheet, row, 28, note_28["title"])
    if details.get("as18_exempt"):
        sheet.cell(row=row, column=1, value="AS 18 exemption basis")
        sheet.cell(row=row, column=2, value=details.get("as18_exemption_basis"))
        return row + 3
    parties = details.get("parties", [])
    if isinstance(parties, list) and parties:
        row = _write_table_header(sheet, row, ("Related party", "Relationship"))
        for party in parties:
            if isinstance(party, Mapping):
                sheet.cell(row=row, column=1, value=party.get("name"))
                sheet.cell(row=row, column=2, value=party.get("relationship"))
                row += 1
        row += 1
    transactions = details.get("transactions", [])
    if isinstance(transactions, list) and transactions:
        row = _write_table_header(
            sheet,
            row,
            ("Related party", "Nature of transaction", "Current year", "Previous year"),
        )
        for transaction in transactions:
            if isinstance(transaction, Mapping):
                sheet.cell(row=row, column=1, value=transaction.get("party_name"))
                sheet.cell(row=row, column=2, value=transaction.get("nature"))
                sheet.cell(row=row, column=3, value=_amount(transaction.get("amount_cy")))
                sheet.cell(
                    row=row,
                    column=4,
                    value=_optional_amount(transaction.get("amount_py")) or 0,
                )
                row += 1
        row += 1
    for key, label in (
        ("outstanding_balances", "Outstanding balances"),
        ("doubtful_debt_provisions", "Provision for doubtful debts"),
        ("write_offs", "Write-offs during the year"),
    ):
        amount_rows = details.get(key)
        if isinstance(amount_rows, list) and amount_rows:
            row = _write_table_header(
                sheet,
                row,
                ("Category", "Particulars", "Current year", "Previous year"),
            )
            row = _write_amount_rows(sheet, row, category=label, rows=amount_rows)
            row += 1
    if details.get("no_transactions"):
        sheet.cell(
            row=row,
            column=1,
            value="No related party transactions occurred during the year.",
        )
        row += 1
    return row + 2


def _write_note_29_disclosure(sheet: Worksheet, row: int, note_29: dict) -> int:
    details = note_29.get("events_after_reporting_period", {})
    if not _is_applicable(details):
        return row
    row = _write_note_heading(sheet, row, 29, note_29["title"])
    if details.get("no_events"):
        sheet.cell(
            row=row,
            column=1,
            value="No material events occurred after the reporting period.",
        )
        return row + 3
    row = _write_table_header(
        sheet,
        row,
        ("Event type", "Description", "Financial effect", "Amount"),
    )
    for key, label in (
        ("adjusting_events", "Adjusting event"),
        ("non_adjusting_events", "Non-adjusting event"),
    ):
        events = details.get(key)
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, Mapping):
                continue
            sheet.cell(row=row, column=1, value=label)
            sheet.cell(row=row, column=2, value=event.get("description"))
            sheet.cell(row=row, column=3, value=event.get("financial_effect"))
            sheet.cell(row=row, column=4, value=_optional_amount(event.get("amount_cy")) or 0)
            row += 1
    return row + 2


def _write_note_30_disclosure(sheet: Worksheet, row: int, note_30: dict) -> int:
    details = note_30.get("segment_information", {})
    if not _is_applicable(details):
        return row
    row = _write_note_heading(sheet, row, 30, note_30["title"])
    if details.get("as17_exempt"):
        sheet.cell(row=row, column=1, value="AS 17 exemption basis")
        sheet.cell(row=row, column=2, value=details.get("as17_exemption_basis"))
        return row + 3
    if details.get("primary_basis"):
        sheet.cell(row=row, column=1, value="Primary reporting basis")
        sheet.cell(row=row, column=2, value=details.get("primary_basis"))
        row += 2
    row = _write_table_header(
        sheet,
        row,
        ("Segment", "Revenue", "Result", "Assets", "Liabilities"),
    )
    segments = details.get("segments", [])
    if isinstance(segments, list):
        for segment in segments:
            if not isinstance(segment, Mapping):
                continue
            sheet.cell(row=row, column=1, value=segment.get("name"))
            sheet.cell(row=row, column=2, value=_amount(segment.get("revenue_cy")))
            sheet.cell(row=row, column=3, value=_amount(segment.get("result_cy")))
            sheet.cell(row=row, column=4, value=_amount(segment.get("assets_cy")))
            sheet.cell(row=row, column=5, value=_amount(segment.get("liabilities_cy")))
            row += 1
    return row


def write_official_notes_4_to_6_sections(sheet: Worksheet, canonical_notes: dict) -> None:
    _write_official_note_4_section(sheet, canonical_notes["note_4"])
    _write_official_note_5_section(sheet, canonical_notes["note_5"])
    _write_official_note_6_section(sheet, canonical_notes["note_6"])


def write_official_notes_7_to_10_sections(sheet: Worksheet, canonical_notes: dict) -> None:
    _write_official_note_7_section(sheet, canonical_notes["note_7"])
    _write_official_note_8_section(sheet, canonical_notes["note_8"])
    write_official_note_9_section(sheet, canonical_notes["note_9"])
    write_official_note_10_section(sheet, canonical_notes["note_10"])


def _write_official_note_4_section(sheet: Worksheet, note_4: dict) -> None:
    _write_cells(
        sheet,
        {
            "A7": 4,
            "B7": "Reserves and surplus",
            "A8": "(a)",
            "B8": "Capital Reserve",
            "A9": "(b)",
            "B9": "Revaluation Reserve",
            "A10": "(c)",
            "B10": "Other Reserve (Please specify)",
            "A11": "(d)",
            "B11": "Undistributed Surplus (Balance from statement of profit and loss)",
            "B12": "Total",
        },
    )
    categories = note_4.get("categories", {})
    other_reserves = (
        _amount(categories.get("general_reserve"))
        + _amount(categories.get("revenue_reserve"))
        + _amount(categories.get("others"))
    )
    _write_cells(
        sheet,
        {
            "G8": _amount(categories.get("capital_reserve")),
            "G9": _amount(categories.get("revaluation_reserve")),
            "G10": other_reserves,
            "G11": _amount(categories.get("undistributed_surplus")),
            "G12": "=SUM(G8:G11)",
            "I8": 0,
            "I9": 0,
            "I10": 0,
            "I11": 0,
            "I12": "=SUM(I8:I11)",
        },
    )
    _bold_label_rows(sheet, (7, 12))


def _write_official_note_5_section(sheet: Worksheet, note_5: dict) -> None:
    _write_cells(
        sheet,
        {
            "A15": "=A7+1",
            "B15": "Borrowings",
            "G14": "Long Term",
            "J14": "Short Term",
            "B17": "Secured \n",
            "A18": "(a)",
            "B18": "Term loans",
            "B19": "from banks",
            "B20": "from other parties",
            "A22": "(b)",
            "B22": "Loans repayable on demand",
            "B23": "from banks",
            "B24": "from other parties",
            "A26": "(c)",
            "B26": "Deferred payment liabilities",
            "A27": "(d)",
            "B27": "Loans and advances from related parties",
            "A28": "(e)",
            "B28": "Long term/current maturitites of finance lease obligation",
            "A29": "(f)",
            "B29": "Other loans advances (specify nature)",
            "B30": "Total (A)",
            "B32": "Unsecured",
            "A33": "(a)",
            "B33": "Term loans",
            "B34": "from banks",
            "B35": "from other parties",
            "A37": "(b)",
            "B37": "Loans repayable on demand",
            "B38": "from banks",
            "B39": "from other parties",
            "A41": "(c)",
            "B41": "Deferred payment liabilities ",
            "A42": "(d)",
            "B42": "Loans and advances from related parties",
            "A43": "(e)",
            "B43": "Long term/current maturitites of finance lease obligation",
            "A44": "(f)",
            "B44": "Other loans advances (specify nature)",
            "B45": "Total (B)",
            "B47": "Total (A) + (B)",
            "B48": "Foot Note:",
            "A49": "(i)",
            "B49": "Nature of the Security to be specified separately.",
            "A50": "(ii)",
            "B50": "Terms of repayment of terms loans and other loans shall be stated.",
            "A51": "(iii)",
            "B51": (
                "Where loans guranteed by partners/proprietors/owners aggregate of "
                "such amount under each head shall be disclosed."
            ),
        },
    )
    buckets = _borrowing_note_buckets(note_5.get("borrowings", []))
    borrowing_rows = set(_BORROWING_LONG_TERM_ROWS.values()) | set(
        _BORROWING_SHORT_TERM_ROWS.values()
    )
    for row in borrowing_rows:
        sheet.cell(row=row, column=7, value=0)
        sheet.cell(row=row, column=9, value=0)
        sheet.cell(row=row, column=10, value=0)
    for key, row in _BORROWING_LONG_TERM_ROWS.items():
        sheet.cell(row=row, column=7, value=buckets["long_term"].get(key, Decimal("0.00")))
        sheet.cell(row=row, column=9, value=0)
    for key, row in _BORROWING_SHORT_TERM_ROWS.items():
        sheet.cell(row=row, column=10, value=buckets["short_term"].get(key, Decimal("0.00")))
    _write_cells(
        sheet,
        {
            "G30": "=SUM(G19:G29)",
            "I30": "=SUM(I19:I29)",
            "J30": "=SUM(J19:J29)",
            "G45": "=SUM(G34:G44)",
            "I45": "=SUM(I34:I44)",
            "J45": "=SUM(J34:J44)",
            "G47": "=G30+G45",
            "I47": "=I30+I45",
            "J47": "=J30+J45",
        },
    )
    _bold_label_rows(sheet, (15, 17, 30, 32, 45, 47, 48))


_BORROWING_LONG_TERM_ROWS = {
    "secured_term_loan_banks": 19,
    "secured_term_loan_other_parties": 20,
    "secured_deferred_payment_liability": 26,
    "secured_related_party_loan": 27,
    "secured_finance_lease_obligation": 28,
    "secured_other_loan": 29,
    "unsecured_term_loan_banks": 34,
    "unsecured_term_loan_other_parties": 35,
    "unsecured_deferred_payment_liability": 41,
    "unsecured_related_party_loan": 42,
    "unsecured_finance_lease_obligation": 43,
    "unsecured_other_loan": 44,
}
_BORROWING_SHORT_TERM_ROWS = {
    "secured_term_loan_banks": 19,
    "secured_term_loan_other_parties": 20,
    "secured_loan_repayable_on_demand_banks": 23,
    "secured_loan_repayable_on_demand_other_parties": 24,
    "secured_deferred_payment_liability": 26,
    "secured_related_party_loan": 27,
    "secured_finance_lease_obligation": 28,
    "secured_other_loan": 29,
    "unsecured_term_loan_banks": 34,
    "unsecured_term_loan_other_parties": 35,
    "unsecured_loan_repayable_on_demand_banks": 38,
    "unsecured_loan_repayable_on_demand_other_parties": 39,
    "unsecured_deferred_payment_liability": 41,
    "unsecured_related_party_loan": 42,
    "unsecured_finance_lease_obligation": 43,
    "unsecured_other_loan": 44,
}


def _write_official_note_6_section(sheet: Worksheet, note_6: dict) -> None:
    _write_cells(
        sheet,
        {
            "A54": "=A15+1",
            "B54": "Deferred tax liabilities/(asset) (Net)",
            "E54": "=G15",
            "G54": "Charge/ (benefit) for the year",
            "I54": "=I15",
            "B55": "Deferred tax asset",
            "B56": "   Expenses provided but allowable in Income Tax on payment basis",
            "B57": "   Provision for doubtful debts",
            "B58": "   Difference between book depreciation & tax depreciation",
            "B59": "   Others (please specify)",
            "B60": "Gross deferred tax asset (A)",
            "B61": "Deferred tax liability",
            "B62": "   Difference between book depreciation & tax depreciation",
            "B63": "   Others (please specify)",
            "B64": "Gross deferred tax liability (B)",
            "B66": "Net deferred tax liability/(asset) (B-A)",
        },
    )
    _write_deferred_tax_rows(
        sheet,
        note_6.get("deferred_tax_assets", {}),
        {
            "expenses_allowable_on_payment": 56,
            "provision_for_doubtful_debts": 57,
            "depreciation_timing_difference": 58,
            "others": 59,
        },
        charge_formula_template="=I{row}-E{row}",
    )
    _write_deferred_tax_rows(
        sheet,
        note_6.get("deferred_tax_liabilities", {}),
        {
            "depreciation_timing_difference": 62,
            "others": 63,
        },
        charge_formula_template="=E{row}-I{row}",
    )
    _write_cells(
        sheet,
        {
            "E60": "=SUM(E56:E59)",
            "G60": "=SUM(G56:G59)",
            "I60": "=SUM(I56:I59)",
            "E64": "=SUM(E62:E63)",
            "G64": "=SUM(G62:G63)",
            "I64": "=SUM(I62:I63)",
            "E66": "=E64-E60",
            "G66": "=G64-G60",
            "I66": "=I64-I60",
        },
    )
    _bold_label_rows(sheet, (54, 55, 60, 61, 64, 66))


def _write_official_note_7_section(sheet: Worksheet, note_7: dict) -> None:
    _write_cells(
        sheet,
        {
            "A6": 7,
            "B6": "Other long-term liabilities ",
            "B7": "Advance from customers",
            "B8": "Others (please specify)",
            "B9": "Total Other long-term liabilities",
        },
    )
    categories = note_7.get("categories", {})
    _write_cells(
        sheet,
        {
            "F7": _amount(categories.get("advances_from_customers")),
            "F8": _amount(categories.get("others")),
            "F9": "=SUM(F7:F8)",
            "H7": 0,
            "H8": 0,
            "H9": "=SUM(H7:H8)",
        },
    )
    _bold_label_rows(sheet, (6, 9))


def _write_official_note_8_section(sheet: Worksheet, note_8: dict) -> None:
    _write_cells(
        sheet,
        {
            "A11": "='Balance Sheet'!C16",
            "B11": "Provisions",
            "C11": "Long term",
            "F11": "Short term",
            "A13": "(a)",
            "B13": "Provision for employee benefits",
            "B14": "Provision for gratuity",
            "B15": "Provision for leave Encashment",
            "A17": "(b)",
            "B17": "Other provisions",
            "B18": "Provision for Income tax [net of advance tax of Rs.___  (previous year Rs.___)",
            "B19": (
                "Other Provisions (Please Specify - eg/- Provision for warranties / "
                "Provision for Sales Return)"
            ),
            "B20": "Other (specify nature)",
            "B21": "Total Provisions",
        },
    )
    buckets = note_8.get("buckets", {})
    _write_provision_bucket(sheet, buckets.get("long_term", {}), column=3)
    _write_provision_bucket(sheet, buckets.get("short_term", {}), column=6)
    _write_cells(
        sheet,
        {
            "E14": 0,
            "E15": 0,
            "E17": 0,
            "E18": 0,
            "E19": 0,
            "E20": 0,
            "H14": 0,
            "H15": 0,
            "H17": 0,
            "H18": 0,
            "H19": 0,
            "H20": 0,
            "C21": "=SUM(C13:C20)",
            "E21": "=SUM(E13:E20)",
            "F21": "=SUM(F13:F20)",
            "H21": "=SUM(H13:H20)",
        },
    )
    _bold_label_rows(sheet, (11, 13, 17, 21))


def write_official_note_9_section(sheet: Worksheet, note_9: dict) -> None:
    _write_cells(
        sheet,
        {
            "A23": 9,
            "B23": "Trade payables",
            "A24": "(a)",
            "B24": "Total outstanding dues of micro, small and medium enterprises",
            "A25": "(b)",
            "B25": (
                "Total outstanding dues of creditors other than micro, small and "
                "medium enterprises"
            ),
            "B26": "Total Trade payables",
            "B28": (
                "Disclosure relating to suppliers registered under MSMED Act based on the "
                "information available with the entity Company:"
            ),
            "B29": "Particulars",
            "B30": (
                "(a) Amount remaining unpaid to any supplier at the end of each "
                "accounting year:"
            ),
            "B31": "Principal",
            "B32": "Interest",
            "B33": "Total",
            "B34": (
                " (b) The amount of interest paid by the buyer in terms of section 16 of the "
                "MSMED Act, along with the amount of the payment made to the supplier beyond "
                "the appointed day during each accounting year."
            ),
            "B35": (
                "(c) The amount of interest due and payable for the period of delay in making "
                "payment (which have been paid but beyond the appointed day during the year) "
                "but without adding the interest specified under the MSMED Act."
            ),
            "B36": (
                "(d) The amount of interest accrued and remaining unpaid at the end of each "
                "accounting year."
            ),
            "B37": (
                "(e) The amount of further interest remaining due and payable even in the "
                "succeeding years, until such date when the interest dues above are actually "
                "paid to the small enterprise, for the purpose of disallowance of a deductible "
                "expenditure under section 23 of the MSMED Act."
            ),
        },
    )
    trade_payables = note_9.get("trade_payables", {})
    msmed = note_9.get("msmed_details", {})
    _write_cells(
        sheet,
        {
            "F23": _amount(note_9.get("total_cy")),
            "F24": _amount(trade_payables.get("msme_total_cy")),
            "F25": _amount(trade_payables.get("other_creditors_total_cy")),
            "F26": "=SUM(F24:F25)",
            "F29": _amount(note_9.get("total_cy")),
            "F31": _amount(msmed.get("principal_outstanding")),
            "F32": _amount(msmed.get("interest_outstanding")),
            "F33": "=SUM(F31:F32)",
            "F34": _amount(msmed.get("interest_paid")),
            "F35": _amount(msmed.get("payments_beyond_appointed_day")),
            "F36": _amount(msmed.get("interest_accrued_unpaid")),
            "F37": _amount(msmed.get("further_interest_due")),
        },
    )
    _bold_label_rows(sheet, (23, 26, 28, 29, 30, 33))


def write_official_note_10_section(sheet: Worksheet, note_10: dict) -> None:
    _write_cells(
        sheet,
        {
            "A39": "='Balance Sheet'!C21",
            "B39": "Other current liabilities",
            "A40": "(a)",
            "B40": "Current maturities of finance lease obligations",
            "A41": "(b)",
            "B41": "Interest accrued but not due on borrowings",
            "A42": "(c)",
            "B42": "Interest accrued and due on borrowings",
            "A43": "(d)",
            "B43": "Income received in advance",
            "A44": "(e)",
            "B44": "Unearned revenue",
            "A45": "(f)",
            "B45": "Goods and Service tax payable",
            "A46": "(g)",
            "B46": "TDS payable",
            "A47": "(h)",
            "B47": "Other payables (specify nature)",
            "B48": "Total Other current liabilities",
        },
    )
    categories = note_10.get("categories", {})
    row_by_category = {
        "current_maturities_of_long_term_debt": 40,
        "interest_accrued_but_not_due": 41,
        "interest_accrued_and_due": 42,
        "income_received_in_advance": 43,
        "unearned_revenue": 44,
        "gst_payable": 45,
        "tds_payable": 46,
        "other_payables": 47,
    }
    for category, row in row_by_category.items():
        sheet.cell(row=row, column=6, value=_amount(categories.get(category)))
        sheet.cell(row=row, column=8, value=0)
    _write_cells(
        sheet,
        {
            "F39": "=F48",
            "H39": "=H48",
            "F48": "=SUM(F40:F47)",
            "H48": "=SUM(H40:H47)",
        },
    )
    _bold_label_rows(sheet, (39, 48))


def write_official_note_11_section(sheet: Worksheet, note_11: dict) -> None:
    _write_cells(
        sheet,
        {
            "A5": "='Balance Sheet'!C29",
            "B5": "Property, Plant and Equipment and Intangible Assets (owned assets)",
            "B6": "Particulars /Assets",
            "C6": "TANGIBLE ASSETS",
            "B8": "Gross Block",
            "B17": "Depreciation/Adjustments",
            "B26": "Net Block",
            "B32": "Particulars /Assets",
            "C32": "INTANGIBLE ASSETS",
            "B34": "Gross Block",
            "B43": "Amortization/Adjustment",
            "B52": "Net Block",
            "B57": "Capital Work in Progress",
            "I57": "Intangible assets under development",
            "B59": "Opening Balance",
            "B60": "Add: Additions during the year",
            "B61": "Less: Capitalized during the year",
            "B62": "Closing Balance (B)",
            "I59": "Opening Balance",
            "I60": "Add: Additions during the year",
            "I61": "Less: Capitalized during the year",
            "I62": "Closing Balance (B)",
        },
    )
    _write_asset_schedule(
        sheet,
        note_11.get("tangible_assets", {}),
        column_by_asset=_TANGIBLE_ASSET_COLUMNS,
        row_offset=0,
        total_column=10,
    )
    _write_asset_schedule(
        sheet,
        note_11.get("intangible_assets", {}),
        column_by_asset=_INTANGIBLE_ASSET_COLUMNS,
        row_offset=26,
        total_column=12,
    )
    _write_capital_work_in_progress(sheet, note_11.get("cwip", {}), column_cy=4, column_py=5)
    _write_capital_work_in_progress(
        sheet,
        note_11.get("intangible_assets_under_development", {}),
        column_cy=11,
        column_py=12,
    )
    _bold_label_rows(sheet, (5, 6, 8, 17, 26, 32, 34, 43, 52, 57, 62))


_TANGIBLE_ASSET_COLUMNS = {
    "freehold_land": 3,
    "buildings": 4,
    "plant_and_equipment": 5,
    "office_equipment": 6,
    "furniture_and_fixtures": 7,
    "vehicles": 8,
}
_INTANGIBLE_ASSET_COLUMNS = {
    "goodwill": 3,
    "brands_trademarks": 4,
    "computer_software": 5,
    "mining_rights": 6,
    "masthead_publishing_title": 7,
    "copyrights_patents": 8,
    "recipes_formulae": 9,
    "licenses_franchise": 10,
}


def write_official_notes_12_to_18_sections(sheet: Worksheet, canonical_notes: dict) -> None:
    _write_official_note_12_section(sheet, canonical_notes["note_12"])
    _write_official_note_13_section(sheet, canonical_notes["note_13"])
    _write_official_note_14_section(sheet, canonical_notes["note_14"])
    _write_official_note_15_section(sheet, canonical_notes["note_15"])
    _write_official_note_16_section(sheet, canonical_notes["note_16"])
    _write_official_note_17_section(sheet, canonical_notes["note_17"])
    _write_official_note_18_section(sheet, canonical_notes["note_18"])


def _write_official_note_12_section(sheet: Worksheet, note_12: dict) -> None:
    _write_cells(
        sheet,
        {
            "A5": "='Balance Sheet'!C33",
            "B5": "Investments - Non Current and Current",
            "B7": "Trade Investments -Quoted",
            "B12": "Other Investments",
            "B20": "Total Investments",
            "B22": "Trade Investments - Unquoted",
            "B28": "Other Investments",
            "B36": "Total Investments",
            "B51": "Current Investments",
            "B61": "Net current investments",
            "B71": "Net current investments",
            "B73": "Grand Total",
            "B75": "Aggregate value of quoted investments and market value thereof.",
            "B76": "Aggregate value of quoted investments.",
            "B77": "Aggregate Provision for diminution in value of investments.",
        },
    )
    buckets = _investment_note_buckets(note_12.get("investments", []))
    _write_investment_bucket(sheet, buckets["non_current_quoted"], _NON_CURRENT_QUOTED_ROWS)
    _write_investment_bucket(
        sheet,
        buckets["non_current_unquoted"],
        _NON_CURRENT_UNQUOTED_ROWS,
    )
    _write_investment_bucket(sheet, buckets["current_quoted"], _CURRENT_QUOTED_ROWS)
    _write_investment_bucket(sheet, buckets["current_unquoted"], _CURRENT_UNQUOTED_ROWS)
    disclosures = note_12.get("aggregate_disclosures", {})
    _write_cells(
        sheet,
        {
            "G9": -_amount(buckets["non_current_quoted"].get("provision")),
            "G20": "=SUM(G8:G19)",
            "J20": "=SUM(J8:J19)",
            "G24": -_amount(buckets["non_current_unquoted"].get("provision")),
            "G36": "=SUM(G23:G35)",
            "J36": "=SUM(J23:J35)",
            "G61": "=SUM(G54:G60)",
            "J61": "=SUM(J54:J60)",
            "G71": "=SUM(G64:G70)",
            "J71": "=SUM(J64:J70)",
            "G73": "=G61+G71",
            "J73": "=J61+J71",
            "G75": _amount(disclosures.get("quoted_market_value_cy")),
            "G76": _amount(disclosures.get("quoted_amount_cy")),
            "G77": _amount(disclosures.get("provision_for_diminution_cy")),
            "J75": 0,
            "J76": 0,
            "J77": 0,
        },
    )
    _bold_label_rows(sheet, (5, 7, 12, 20, 22, 28, 36, 51, 61, 71, 73))


_NON_CURRENT_QUOTED_ROWS = {
    "other_entities": 8,
    "partnership_firms": 10,
    "preference_shares": 13,
    "equity_instruments": 14,
    "government_trust_securities": 15,
    "debentures_bonds": 16,
    "mutual_funds": 17,
    "investment_property": 18,
    "others": 19,
}
_NON_CURRENT_UNQUOTED_ROWS = {
    "other_entities": 23,
    "partnership_firms": 26,
    "preference_shares": 29,
    "equity_instruments": 30,
    "government_trust_securities": 31,
    "debentures_bonds": 32,
    "mutual_funds": 33,
    "others": 34,
    "investment_property": 35,
}
_CURRENT_QUOTED_ROWS = {
    "current_maturities": 54,
    "equity_instruments": 55,
    "preference_shares": 56,
    "government_trust_securities": 57,
    "debentures_bonds": 58,
    "mutual_funds": 59,
    "others": 60,
}
_CURRENT_UNQUOTED_ROWS = {
    "current_maturities": 64,
    "equity_instruments": 65,
    "preference_shares": 66,
    "government_trust_securities": 67,
    "debentures_bonds": 68,
    "mutual_funds": 69,
    "others": 70,
}


def _write_official_note_13_section(sheet: Worksheet, note_13: dict) -> None:
    _write_cells(
        sheet,
        {
            "A80": "='Balance Sheet'!C35",
            "B80": "Loans and advances",
            "A81": "A",
            "B81": "(Secured)",
            "A102": "B",
            "B102": "Loans and advances",
            "B103": "(Unsecured)",
            "B123": "Total (A + B)",
        },
    )
    buckets = note_13.get("buckets", {})
    _write_loan_advance_bucket(
        sheet,
        buckets.get("long_term_secured", {}),
        row_by_category=_SECURED_LOAN_ADVANCE_ROWS,
        column=6,
    )
    _write_loan_advance_bucket(
        sheet,
        buckets.get("short_term_secured", {}),
        row_by_category=_SECURED_LOAN_ADVANCE_ROWS,
        column=9,
    )
    _write_loan_advance_bucket(
        sheet,
        buckets.get("long_term_unsecured", {}),
        row_by_category=_UNSECURED_LOAN_ADVANCE_ROWS,
        column=6,
    )
    _write_loan_advance_bucket(
        sheet,
        buckets.get("short_term_unsecured", {}),
        row_by_category=_UNSECURED_LOAN_ADVANCE_ROWS,
        column=9,
    )
    _write_cells(
        sheet,
        {
            "F87": "=SUM(F84:F86)",
            "I87": "=SUM(I84:I86)",
            "F99": "=SUM(F90:F98)",
            "I99": "=SUM(I90:I98)",
            "F100": "=F87+F99+F88",
            "I100": "=I87+I99+I88",
            "F108": "=SUM(F105:F107)",
            "I108": "=SUM(I105:I107)",
            "F120": "=SUM(F111:F119)",
            "I120": "=SUM(I111:I119)",
            "F121": "=F108+F120+F109",
            "I121": "=I108+I120+I109",
            "F123": "=F100+F121",
            "I123": "=I100+I121",
            "G100": 0,
            "J100": 0,
            "G121": 0,
            "J121": 0,
            "G123": 0,
            "J123": 0,
        },
    )
    _bold_label_rows(sheet, (80, 81, 100, 102, 103, 121, 123))


_SECURED_LOAN_ADVANCE_ROWS = {
    "capital_advances": 84,
    "partners_or_relatives": 88,
    "others": 90,
    "prepaid_expenses": 91,
    "advance_tax_tds": 92,
    "gst_input_credit": 96,
    "security_deposits": 97,
    "government_balances": 98,
}
_UNSECURED_LOAN_ADVANCE_ROWS = {
    "capital_advances": 105,
    "partners_or_relatives": 109,
    "others": 111,
    "prepaid_expenses": 112,
    "advance_tax_tds": 113,
    "gst_input_credit": 117,
    "security_deposits": 118,
    "government_balances": 119,
}


def _write_official_note_14_section(sheet: Worksheet, note_14: dict) -> None:
    _write_cells(
        sheet,
        {
            "A125": "='Balance Sheet'!C36",
            "B125": "Other non-current assets",
            "A126": "(a)",
            "B126": "Security Deposits",
            "A127": "(b)",
            "B127": "Prepaid expenses",
            "A128": "(c)",
            "B128": "Others (Specify nature)",
            "B129": "Total other non-current other assets",
        },
    )
    categories = note_14.get("categories", {})
    _write_cells(
        sheet,
        {
            "I126": _amount(categories.get("security_deposits")),
            "I127": _amount(categories.get("prepaid_expenses")),
            "I128": _amount(categories.get("others")),
            "I129": "=SUM(I126:I128)",
            "J126": 0,
            "J127": 0,
            "J128": 0,
            "J129": "=SUM(J126:J128)",
        },
    )
    _bold_label_rows(sheet, (125, 129))


def _write_official_note_15_section(sheet: Worksheet, note_15: dict) -> None:
    _write_cells(
        sheet,
        {
            "A131": "='Balance Sheet'!C40",
            "B131": "Inventories",
            "I131": "31-March-20XX",
            "J131": "31-March-20XX",
            "A132": "(a)",
            "B132": "Raw materials",
            "A133": "(b)",
            "B133": "Work-in-progress",
            "A134": "(c)",
            "B134": "Finished goods",
            "A135": "(d)",
            "B135": "Stock-in-trade",
            "A136": "(e)",
            "B136": "Stores and spares",
            "A137": "(f)",
            "B137": "Loose Tools",
            "A138": "(g)",
            "B138": "Others (Specify nature)",
            "B139": "[Goods in transit to be disclosed under relevant sub-head of inventories]",
            "B140": "Total",
        },
    )
    categories = note_15.get("inventory_breakup", {}).get("categories", {})
    row_by_category = {
        "raw_materials": 132,
        "work_in_progress": 133,
        "finished_goods": 134,
        "stock_in_trade": 135,
        "stores_and_spares": 136,
        "loose_tools": 137,
        "others": 138,
    }
    for category, row in row_by_category.items():
        values = categories.get(category, {})
        sheet.cell(row=row, column=9, value=_amount(values.get("current_year")))
        sheet.cell(row=row, column=10, value=_optional_amount(values.get("previous_year")))
    _write_cells(sheet, {"I140": "=SUM(I132:I139)", "J140": "=SUM(J132:J139)"})
    _bold_label_rows(sheet, (131, 140))


def _write_official_note_16_section(sheet: Worksheet, note_16: dict) -> None:
    _write_cells(
        sheet,
        {
            "A142": "='Balance Sheet'!C41",
            "B142": "Trade receivables",
            "I142": "31-March-20XX",
            "J142": "31-March-20XX",
            "B143": (
                "Outstanding for a period less than 6 months from the date they are due "
                "for receipt"
            ),
            "A144": "(a)",
            "B144": "Secured Considered good",
            "A145": "(b)",
            "B145": "Unsecured Considered good",
            "A146": "(c)",
            "B146": "Doubtful",
            "B147": "Less: Provision for doubtful receivables",
            "B149": (
                "Outstanding for a period exceeding 6 months from the date they are due "
                "for receipt"
            ),
            "A150": "(a)",
            "B150": "Secured Considered good",
            "A151": "(b)",
            "B151": "Unsecured Considered good",
            "A152": "(c)",
            "B152": "Doubtful",
            "B153": "Less: Provision for doubtful receivables",
            "B154": "Unbilled receivables",
            "B156": "Total",
        },
    )
    sections = note_16.get("ageing", {}).get("sections", {})
    not_due = sections.get("not_due_over_six_months", {})
    overdue = sections.get("over_six_months", {})
    allowance = _amount(note_16.get("allowance_for_doubtful_receivables"))
    _write_cells(
        sheet,
        {
            "I144": _amount(not_due.get("secured_considered_good")),
            "I145": _amount(not_due.get("unsecured_considered_good")),
            "I146": _amount(not_due.get("doubtful")),
            "I147": 0,
            "I148": "=SUM(I144:I147)",
            "I150": _amount(overdue.get("secured_considered_good")),
            "I151": _amount(overdue.get("unsecured_considered_good")),
            "I152": _amount(overdue.get("doubtful")),
            "I153": -allowance if allowance else 0,
            "I154": 0,
            "I155": "=SUM(I150:I154)",
            "I156": "=I148+I155",
            "J144": 0,
            "J145": 0,
            "J146": 0,
            "J147": 0,
            "J148": "=SUM(J144:J147)",
            "J150": 0,
            "J151": 0,
            "J152": 0,
            "J153": 0,
            "J154": 0,
            "J155": "=SUM(J150:J154)",
            "J156": "=J148+J155",
        },
    )
    _bold_label_rows(sheet, (142, 143, 149, 156))


def _write_official_note_17_section(sheet: Worksheet, note_17: dict) -> None:
    _write_cells(
        sheet,
        {
            "A158": "='Balance Sheet'!C42",
            "B158": "Cash and Bank Balances",
            "I158": "31-March-20XX",
            "J158": "31-March-20XX",
            "A159": "A",
            "B159": "Cash and cash equivalents",
            "A160": "(a)",
            "B160": "  On current accounts",
            "A161": "(b)",
            "B161": "Cash credit account (Debit balance)",
            "A162": "(c)",
            "B162": "Fixed Deposits",
            "B163": "  Deposits with original maturity of less than three months",
            "A164": "(d)",
            "B164": "Cheques, drafts on hand",
            "A165": "(e)",
            "B165": "Cash on hand",
            "B166": "Total ",
            "C166": "(I)",
            "A168": "B",
            "B168": "Other bank balances",
            "A169": "(a)",
            "B169": "Bank Deposits",
            "A170": "(i)",
            "B170": "Earmarked Bank Deposits",
            "A171": "(ii)",
            "B171": (
                "Deposits with original maturity for more than 3 months but less than "
                "12 months from reporting date"
            ),
            "A172": "(iii)",
            "B172": "Margin money or deposits under lien ",
            "A173": "(iv)",
            "B173": "Others (specify nature)",
            "B174": "Total other bank balances",
            "C174": "(II)",
            "B175": "Total Cash and bank balances",
            "C175": "(I+II)",
        },
    )
    cash_equivalents = note_17.get("cash_and_cash_equivalents", {}).get("categories", {})
    other_bank_balances = note_17.get("other_bank_balances", {}).get("categories", {})
    cash_equivalent_rows = {
        "current_accounts": 160,
        "cash_credit_debit_balance": 161,
        "fixed_deposits_less_than_three_months": 163,
        "cheques_drafts_on_hand": 164,
        "cash_on_hand": 165,
    }
    other_bank_rows = {
        "earmarked_deposits": 170,
        "deposits_more_than_three_months": 171,
        "margin_money_or_lien_deposits": 172,
        "others": 173,
    }
    for category, row in cash_equivalent_rows.items():
        sheet.cell(row=row, column=9, value=_amount(cash_equivalents.get(category)))
        sheet.cell(row=row, column=10, value=0)
    for category, row in other_bank_rows.items():
        sheet.cell(row=row, column=9, value=_amount(other_bank_balances.get(category)))
        sheet.cell(row=row, column=10, value=0)
    _write_cells(
        sheet,
        {
            "I166": "=SUM(I160:I165)",
            "J166": "=SUM(J160:J165)",
            "I174": "=SUM(I170:I173)",
            "J174": "=SUM(J170:J173)",
            "I175": "=I166+I174",
            "J175": "=J166+J174",
        },
    )
    _bold_label_rows(sheet, (158, 159, 166, 168, 174, 175))


def _write_official_note_18_section(sheet: Worksheet, note_18: dict) -> None:
    _write_cells(
        sheet,
        {
            "A177": "='Balance Sheet'!C44",
            "B177": "Other current assets",
            "I177": "31-March-20XX",
            "J177": "31-March-20XX",
            "B178": "(Specify nature)",
            "B179": (
                "(This is an all-inclusive heading, which incorporates current assets "
                "that do not fit into any other asset categories)"
            ),
            "A180": "(a)",
            "B180": "Interest accrued but not due on deposits",
            "A181": "(b)",
            "B181": "Interest accrued and due on deposits",
            "B182": "Total ",
        },
    )
    categories = note_18.get("categories", {})
    _write_cells(
        sheet,
        {
            "I180": _amount(categories.get("interest_accrued_but_not_due")),
            "I181": _amount(categories.get("interest_accrued_and_due")),
            "I182": "=SUM(I180:I181)",
            "J180": 0,
            "J181": 0,
            "J182": "=SUM(J180:J181)",
        },
    )
    _bold_label_rows(sheet, (177, 182))


def write_official_pl_note_sections(sheet: Worksheet, canonical_notes: dict) -> None:
    _write_official_note_19_section(sheet, canonical_notes["note_19"])
    _write_official_note_20_section(sheet, canonical_notes["note_20"])
    _write_official_note_21_section(sheet, canonical_notes["note_21"])
    _write_official_note_22_section(sheet, canonical_notes["note_22"])
    _write_official_note_23_section(sheet, canonical_notes["note_23"])
    _write_official_note_24_section(sheet, canonical_notes["note_24"])
    _write_official_note_25_section(sheet, canonical_notes["note_25"])
    _write_official_note_26_section(sheet, canonical_notes["note_26"])


def _write_official_note_19_section(sheet: Worksheet, note_19: dict) -> None:
    _write_cells(
        sheet,
        {
            "A5": "='Statement of P&L'!C6",
            "B5": "Revenue from operations",
            "A6": "(a)",
            "B6": "Sale of products",
            "A7": "(b)",
            "B7": "Sale of services",
            "A8": "(c)",
            "B8": "Grants or donations received ",
            "A9": "(d)",
            "B9": "Other operating revenue",
            "B10": "Revenue from operations (Gross)",
            "B11": "Less: Excise duty",
            "B12": "Revenue from operations (Net)",
        },
    )
    categories = note_19.get("categories", {})
    _write_category_rows(
        sheet,
        categories,
        {
            "sale_of_products": 6,
            "sale_of_services": 7,
            "grants_donations": 8,
            "other_operating_revenue": 9,
        },
    )
    _write_cells(
        sheet,
        {
            "E10": "=SUM(E6:E9)",
            "G10": "=SUM(G6:G9)",
            "E11": _amount(note_19.get("excise_duty_cy")),
            "G11": 0,
            "E12": "=E10-E11",
            "G12": "=G10-G11",
        },
    )
    _bold_label_rows(sheet, (5, 10, 12))


def _write_official_note_20_section(sheet: Worksheet, note_20: dict) -> None:
    _write_cells(
        sheet,
        {
            "A14": "='Statement of P&L'!C7",
            "B14": "Other income",
            "A15": "(a)",
            "B15": "Interest income ",
            "A16": "(b)",
            "B16": "Dividend income",
            "A17": "(c)",
            "B17": "Net gain on sale of investments",
            "A18": "(d)",
            "B18": "Other non-operating income (Please specify)",
            "B19": "Total other income",
        },
    )
    _write_category_rows(
        sheet,
        note_20.get("categories", {}),
        {
            "interest_income": 15,
            "dividend_income": 16,
            "gain_on_sale_of_investments": 17,
            "others": 18,
        },
    )
    _write_cells(sheet, {"E19": "=SUM(E15:E18)", "G19": "=SUM(G15:G18)"})
    _bold_label_rows(sheet, (14, 19))


def _write_official_note_21_section(sheet: Worksheet, note_21: dict) -> None:
    _write_cells(
        sheet,
        {
            "A21": "='Statement of P&L'!C11",
            "B21": "Cost of Material consumed Delete whatever is not applicable)",
            "A22": "(A)",
            "B22": "Cost of raw material consumed",
            "B23": "Raw material consumed",
            "A24": "(i)",
            "B24": "Inventory at the beginning of the year",
            "A25": "(ii)",
            "B25": "Add : Purchases during the year",
            "A26": "(iii)",
            "B26": "Less: Inventory at the end of the year",
            "B27": "Cost of raw material consumed",
            "B29": "Packing material consumed (if considered as part of raw material)",
            "B35": "Other materials (purchased intermediates and components)",
            "A44": "(B)",
            "B44": "Purchases of stock-in-trade",
            "A45": "(i)",
            "B45": "Stock-in-trade",
            "B48": "Total (B)",
        },
    )
    material_consumed = note_21.get("material_consumed", {})
    _write_consumption_rows(sheet, material_consumed.get("raw_material", {}), 24)
    _write_consumption_rows(sheet, material_consumed.get("packing_material", {}), 30)
    _write_consumption_rows(sheet, material_consumed.get("other_materials", {}), 36)
    purchase_categories = (
        note_21.get("purchases_of_stock_in_trade", {}).get("categories", {})
    )
    _write_cells(
        sheet,
        {
            "E27": "=SUM(E24:E26)",
            "G27": "=SUM(G24:G26)",
            "E33": "=SUM(E30:E32)",
            "G33": "=SUM(G30:G32)",
            "E39": "=SUM(E36:E38)",
            "G39": "=SUM(G36:G38)",
            "E40": "=E39+E33+E27",
            "G40": "=G39+G33+G27",
            "E45": _amount(purchase_categories.get("stock_in_trade")),
            "E46": 0,
            "E47": 0,
            "G45": 0,
            "G46": 0,
            "G47": 0,
            "E48": "=SUM(E45:E47)",
            "G48": "=SUM(G45:G47)",
        },
    )
    _bold_label_rows(sheet, (21, 22, 23, 27, 29, 33, 35, 39, 40, 44, 48))


def _write_official_note_22_section(sheet: Worksheet, note_22: dict) -> None:
    _write_cells(
        sheet,
        {
            "A50": 22,
            "B50": "Changes in inventories of finished goods, work in progress and stock-in trade",
            "B52": "Inventories at the beginning of the year:",
            "A53": "(i)",
            "B53": "Stock-in-trade",
            "A54": "(ii)",
            "B54": "Work in progress ",
            "A55": "(iii)",
            "B55": "Finished goods",
            "D56": "(I)",
            "B57": "Inventories at the end of the year:",
            "A58": "(i)",
            "B58": "Stock-in-trade",
            "A59": "(ii)",
            "B59": "Work in progress ",
            "A60": "(iii)",
            "B60": "Finished goods",
            "D61": "(II)",
            "B63": (
                "(Increase)/decrease in inventories of finished goods, work-in-progress "
                "and  stock-in-trade (I)+(II)"
            ),
        },
    )
    inventories = note_22.get("inventories", {})
    opening = inventories.get("opening", {})
    closing = inventories.get("closing", {})
    for category, row in {
        "stock_in_trade": 53,
        "work_in_progress": 54,
        "finished_goods": 55,
    }.items():
        sheet.cell(row=row, column=5, value=_amount(opening.get(category)))
        sheet.cell(row=row, column=7, value=0)
    for category, row in {
        "stock_in_trade": 58,
        "work_in_progress": 59,
        "finished_goods": 60,
    }.items():
        sheet.cell(row=row, column=5, value=_amount(closing.get(category)))
        sheet.cell(row=row, column=7, value=0)
    _write_cells(
        sheet,
        {
            "E56": "=SUM(E53:E55)",
            "G56": "=SUM(G53:G55)",
            "E61": "=SUM(E58:E60)",
            "G61": "=SUM(G58:G60)",
            "E63": "=E56-E61",
            "G63": "=G56-G61",
        },
    )
    _bold_label_rows(sheet, (50, 52, 57, 63))


def _write_official_note_23_section(sheet: Worksheet, note_23: dict) -> None:
    _write_cells(
        sheet,
        {
            "A66": "='Statement of P&L'!C14",
            "B66": "Employee benefits expense",
            "B67": "(Including contract labour)",
            "A68": "(a)",
            "B68": "Salaries, wages, bonus and other allowances",
            "A69": "(b)",
            "B69": "Contribution to provident and other funds",
            "A70": "(c)",
            "B70": "Gratuity expenses",
            "A71": "(d)",
            "B71": "Staff welfare expenses",
            "B72": "Total Employee benefits expense",
        },
    )
    categories = note_23.get("categories", {})
    salaries = _amount(categories.get("salaries_wages_bonus")) + _amount(
        categories.get("contract_labour")
    )
    _write_cells(
        sheet,
        {
            "E68": salaries,
            "E69": _amount(categories.get("provident_and_other_funds")),
            "E70": _amount(categories.get("gratuity")),
            "E71": _amount(categories.get("staff_welfare")),
            "G68": 0,
            "G69": 0,
            "G70": 0,
            "G71": 0,
            "E72": "=SUM(E68:E71)",
            "G72": "=SUM(G68:G71)",
        },
    )
    _bold_label_rows(sheet, (66, 72))


def _write_official_note_24_section(sheet: Worksheet, note_24: dict) -> None:
    _write_cells(
        sheet,
        {
            "A74": "='Statement of P&L'!C15",
            "B74": "Finance cost",
            "A75": "(a)",
            "B75": "Interest expense (other than interest on partners' capital/member' capital)",
            "A76": "(i)",
            "B76": "   On bank loan",
            "A77": "(ii)",
            "B77": "   On assets on finance lease",
            "A78": "(b)",
            "B78": "Interest on partners' capital/member' capital",
            "A79": "(c)",
            "B79": "Other borrowing costs",
            "A80": "(d)",
            "B80": (
                "Loss on foreign exchange transactions and translations considered as "
                "finance cost (net)"
            ),
            "B81": "Total Finance cost",
        },
    )
    _write_category_rows(
        sheet,
        note_24.get("categories", {}),
        {
            "bank_loans_interest": 76,
            "finance_lease_interest": 77,
            "owners_capital_interest": 78,
            "other_borrowing_costs": 79,
            "foreign_exchange_finance_cost": 80,
        },
    )
    _write_cells(sheet, {"E81": "=SUM(E75:E80)", "G81": "=SUM(G75:G80)"})
    _bold_label_rows(sheet, (74, 81))


def _write_official_note_25_section(sheet: Worksheet, note_25: dict) -> None:
    _write_cells(
        sheet,
        {
            "A83": "='Statement of P&L'!C16",
            "B83": "Depreciation and amortization expense",
            "A84": "(a)",
            "B84": "   on tangible assets (Refer note 11)",
            "A85": "(b)",
            "B85": "   on intangible assets (Refer note 11)",
            "B86": "Total Depreciation and amortization expense",
        },
    )
    _write_category_rows(
        sheet,
        note_25.get("categories", {}),
        {"tangible_assets": 84, "intangible_assets": 85},
    )
    _write_cells(sheet, {"E86": "=SUM(E84:E85)", "G86": "=SUM(G84:G85)"})
    _bold_label_rows(sheet, (83, 86))


def _write_official_note_26_section(sheet: Worksheet, note_26: dict) -> None:
    _write_cells(
        sheet,
        {
            "A88": "='Statement of P&L'!C17",
            "B88": "Other Expenses",
            "B114": "Total",
        },
    )
    _write_category_rows(
        sheet,
        note_26.get("categories", {}),
        {
            "stores_and_spares": 90,
            "power_and_fuel": 91,
            "rent": 92,
            "repairs_buildings": 93,
            "repairs_machinery": 94,
            "insurance": 95,
            "rates_and_taxes": 96,
            "labour_charges": 97,
            "travelling": 98,
            "auditors_remuneration": 99,
            "printing_stationery": 100,
            "communication": 101,
            "legal_professional": 102,
            "advertisement_publicity": 103,
            "business_promotion": 104,
            "commission": 105,
            "clearing_forwarding": 106,
            "loss_on_sale_of_ppe": 107,
            "foreign_exchange_loss": 108,
            "forward_contract_loss": 109,
            "loss_on_sale_of_investments": 110,
            "investment_diminution_provision": 111,
            "doubtful_debts_provision": 112,
            "miscellaneous": 113,
        },
    )
    _write_cells(sheet, {"E114": "=SUM(E90:E113)", "G114": "=SUM(G90:G113)"})
    _bold_label_rows(sheet, (88, 114))


def _write_category_rows(
    sheet: Worksheet,
    categories: Mapping[str, object],
    row_by_category: Mapping[str, int],
) -> None:
    for category, row in row_by_category.items():
        sheet.cell(row=row, column=5, value=_amount(categories.get(category)))
        sheet.cell(row=row, column=7, value=0)


def _write_consumption_rows(sheet: Worksheet, row: Mapping[str, object], start_row: int) -> None:
    sheet.cell(row=start_row, column=5, value=_amount(row.get("opening_inventory_cy")))
    sheet.cell(row=start_row + 1, column=5, value=_amount(row.get("purchases_cy")))
    sheet.cell(
        row=start_row + 2,
        column=5,
        value=-_amount(row.get("closing_inventory_cy")),
    )
    for offset in range(3):
        sheet.cell(row=start_row + offset, column=7, value=0)


def _write_deferred_tax_rows(
    sheet: Worksheet,
    rows: Mapping[str, Mapping[str, object]],
    row_by_category: Mapping[str, int],
    *,
    charge_formula_template: str,
) -> None:
    for category, row_number in row_by_category.items():
        row = rows.get(category, {})
        sheet.cell(row=row_number, column=5, value=_amount(row.get("opening_cy")))
        sheet.cell(
            row=row_number,
            column=7,
            value=charge_formula_template.format(row=row_number),
        )
        sheet.cell(row=row_number, column=9, value=_amount(row.get("closing_cy")))


def _borrowing_note_buckets(borrowings: object) -> dict[str, dict[str, Decimal]]:
    buckets: dict[str, dict[str, Decimal]] = {
        "long_term": {},
        "short_term": {},
    }
    if not isinstance(borrowings, list):
        return buckets
    for borrowing in borrowings:
        if not isinstance(borrowing, Mapping):
            continue
        classification = str(borrowing.get("classification", "long_term"))
        if classification not in buckets:
            classification = "long_term"
        security_status = str(borrowing.get("security_status", "unsecured"))
        if security_status not in {"secured", "unsecured"}:
            security_status = "unsecured"
        borrowing_kind = str(borrowing.get("borrowing_kind", "term_loan"))
        lender_type = str(borrowing.get("lender_type", "other_parties"))
        if borrowing_kind == "term_loan":
            key = f"{security_status}_term_loan_{lender_type}"
        elif borrowing_kind == "loan_repayable_on_demand":
            key = f"{security_status}_loan_repayable_on_demand_{lender_type}"
        else:
            key = f"{security_status}_{borrowing_kind}"
        buckets[classification][key] = buckets[classification].get(
            key,
            Decimal("0.00"),
        ) + _amount(borrowing.get("amount_cy"))
    return buckets


def _write_asset_schedule(
    sheet: Worksheet,
    schedule: Mapping[str, object],
    *,
    column_by_asset: Mapping[str, int],
    row_offset: int,
    total_column: int,
) -> None:
    for asset_class, column in column_by_asset.items():
        block = schedule.get(asset_class, {})
        if not isinstance(block, Mapping):
            block = {}
        _write_asset_block(sheet, block, column=column, row_offset=row_offset)
    total = schedule.get("total", {})
    if not isinstance(total, Mapping):
        total = {}
    _write_asset_block(sheet, total, column=total_column, row_offset=row_offset)


def _write_asset_block(
    sheet: Worksheet,
    block: Mapping[str, object],
    *,
    column: int,
    row_offset: int,
) -> None:
    row_by_field = {
        "gross_block_opening_cy": 9,
        "gross_block_additions_cy": 10,
        "gross_block_deductions_cy": 11,
        "gross_block_opening_py": 12,
        "gross_block_additions_py": 13,
        "gross_block_deductions_py": 14,
        "gross_block_closing_cy": 15,
        "gross_block_closing_py": 16,
        "depn_opening_cy": 18,
        "depn_charge_cy": 19,
        "depn_deductions_cy": 20,
        "depn_opening_py": 21,
        "depn_charge_py": 22,
        "depn_deductions_py": 23,
        "depn_closing_cy": 24,
        "depn_closing_py": 25,
        "net_block_py": 27,
        "net_block_cy": 28,
    }
    for field, row in row_by_field.items():
        sheet.cell(row=row + row_offset, column=column, value=_amount(block.get(field)))


def _write_capital_work_in_progress(
    sheet: Worksheet,
    row: Mapping[str, object],
    *,
    column_cy: int,
    column_py: int,
) -> None:
    _write_cells(
        sheet,
        {
            f"{sheet.cell(row=59, column=column_cy).coordinate}": _amount(
                row.get("opening_cy")
            ),
            f"{sheet.cell(row=60, column=column_cy).coordinate}": _amount(
                row.get("additions_cy")
            ),
            f"{sheet.cell(row=61, column=column_cy).coordinate}": _amount(
                row.get("capitalized_cy")
            ),
            f"{sheet.cell(row=62, column=column_cy).coordinate}": (
                f"={sheet.cell(row=59, column=column_cy).coordinate}+"
                f"{sheet.cell(row=60, column=column_cy).coordinate}-"
                f"{sheet.cell(row=61, column=column_cy).coordinate}"
            ),
            f"{sheet.cell(row=59, column=column_py).coordinate}": _optional_amount(
                row.get("opening_py")
            )
            or 0,
            f"{sheet.cell(row=60, column=column_py).coordinate}": _optional_amount(
                row.get("additions_py")
            )
            or 0,
            f"{sheet.cell(row=61, column=column_py).coordinate}": _optional_amount(
                row.get("capitalized_py")
            )
            or 0,
            f"{sheet.cell(row=62, column=column_py).coordinate}": (
                f"={sheet.cell(row=59, column=column_py).coordinate}+"
                f"{sheet.cell(row=60, column=column_py).coordinate}-"
                f"{sheet.cell(row=61, column=column_py).coordinate}"
            ),
        },
    )


def _write_provision_bucket(
    sheet: Worksheet,
    categories: Mapping[str, object],
    *,
    column: int,
) -> None:
    other_provisions = _amount(categories.get("warranties")) + _amount(
        categories.get("sales_return")
    )
    _write_cells(
        sheet,
        {
            f"{sheet.cell(row=14, column=column).coordinate}": _amount(
                categories.get("gratuity")
            ),
            f"{sheet.cell(row=15, column=column).coordinate}": _amount(
                categories.get("leave_encashment")
            ),
            f"{sheet.cell(row=17, column=column).coordinate}": 0,
            f"{sheet.cell(row=18, column=column).coordinate}": _amount(
                categories.get("income_tax")
            ),
            f"{sheet.cell(row=19, column=column).coordinate}": other_provisions,
            f"{sheet.cell(row=20, column=column).coordinate}": _amount(
                categories.get("others")
            ),
        },
    )


def _investment_note_buckets(investments: object) -> dict[str, dict[str, Decimal]]:
    bucket_names = (
        "non_current_quoted",
        "non_current_unquoted",
        "current_quoted",
        "current_unquoted",
    )
    buckets = {name: {"provision": Decimal("0.00")} for name in bucket_names}
    if not isinstance(investments, list):
        return buckets
    for investment in investments:
        if not isinstance(investment, Mapping):
            continue
        section = str(investment.get("section", "non_current"))
        quotation = str(investment.get("quotation", "unquoted"))
        bucket_name = f"{section}_{quotation}"
        if bucket_name not in buckets:
            bucket_name = "non_current_unquoted"
        category = str(investment.get("category", "others"))
        if section == "current" and category in {
            "other_entities",
            "partnership_firms",
            "investment_property",
        }:
            category = "others"
        book_value = _amount(investment.get("book_value_cy"))
        provision = _amount(investment.get("provision_for_diminution_cy"))
        buckets[bucket_name][category] = buckets[bucket_name].get(
            category,
            Decimal("0.00"),
        ) + book_value
        buckets[bucket_name]["provision"] += provision
    return buckets


def _write_investment_bucket(
    sheet: Worksheet,
    bucket: Mapping[str, object],
    row_by_category: Mapping[str, int],
) -> None:
    for category, row in row_by_category.items():
        sheet.cell(row=row, column=7, value=_amount(bucket.get(category)))
        sheet.cell(row=row, column=10, value=0)


def _write_loan_advance_bucket(
    sheet: Worksheet,
    categories: Mapping[str, object],
    *,
    row_by_category: Mapping[str, int],
    column: int,
) -> None:
    previous_year_column = column + 1
    for category, row in row_by_category.items():
        sheet.cell(row=row, column=column, value=_amount(categories.get(category)))
        sheet.cell(row=row, column=previous_year_column, value=0)


def _write_cells(sheet: Worksheet, cells: Mapping[str, object]) -> None:
    for coordinate, value in cells.items():
        sheet[coordinate] = value


def _bold_label_rows(sheet: Worksheet, rows: tuple[int, ...]) -> None:
    for row in rows:
        sheet.cell(row=row, column=2).font = Font(bold=True)


def _amount(value: object) -> Decimal:
    if value in {None, ""}:
        return Decimal("0.00")
    return Decimal(str(value))


def _optional_amount(value: object) -> Decimal | None:
    if value in {None, ""}:
        return None
    return _amount(value)
