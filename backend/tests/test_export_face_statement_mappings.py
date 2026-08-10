from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from openpyxl import Workbook

from app.application.engagement_state import _statements_payload
from app.application.export_generation import (
    _apply_preparation_profile_visibility,
    _write_balance_sheet_face,
    _write_cash_flow_sheet,
    _write_profit_loss_face,
)


def test_balance_sheet_face_uses_current_note_11_under_development_key() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()
    notes["note_11"]["intangible_assets_under_development"] = {"closing_cy": 250}

    _write_balance_sheet_face(
        sheet,
        entity=SimpleNamespace(name="NCE Test"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={"non_current_liabilities_total_cy": 0},
    )

    assert sheet["D32"].value == 250.0


def test_balance_sheet_face_reconciles_owners_funds_to_canonical_statement() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()
    notes["note_3"]["note_3a"]["total_closing_cy"] = 100
    notes["note_3"]["note_3b"]["total_closing_cy"] = 50
    notes["note_4"]["total_cy"] = 0

    _write_balance_sheet_face(
        sheet,
        entity=SimpleNamespace(name="NCE Test"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={
            "owners_funds_total_cy": 175,
            "non_current_liabilities_total_cy": 0,
        },
    )

    assert sheet["D10"].value == 25.0
    assert sheet["D11"].value == "=SUM(D8:D10)"


def test_balance_sheet_face_uses_canonical_rounding_label_and_entity_terminology() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()

    _write_balance_sheet_face(
        sheet,
        entity=SimpleNamespace(name="AOP Test", constitution="AOP"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={"non_current_liabilities_total_cy": 0},
        rounding_label="Amount in Rs. lakhs",
    )

    assert sheet["D3"].value == "(Amount in Rs. lakhs)"
    assert sheet["B6"].value == "MEMBERS' FUNDS"


def test_balance_sheet_face_hides_nil_current_and_previous_line_rows() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()

    _write_balance_sheet_face(
        sheet,
        entity=SimpleNamespace(name="Nil Rows", constitution="PROPRIETORSHIP"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={"non_current_liabilities_total_cy": 0},
    )

    assert sheet.row_dimensions[10].hidden is True
    assert sheet.row_dimensions[42].hidden is True


def test_balance_sheet_face_includes_all_available_comparative_note_totals() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()
    notes["note_6"]["total_py"] = 30
    notes["note_8"]["rows"] = [
        {"ledger_name": "Long-term provision", "previous_year": 40},
        {"ledger_name": "Short-term provision", "previous_year": 50},
    ]
    notes["note_11"]["rows"] = [
        {"icai_note": "NOTE_11_PPE", "previous_year": -100},
        {"icai_note": "NOTE_11_INTANGIBLES", "previous_year": -60},
        {"icai_note": "NOTE_11_CWIP", "previous_year": -20},
    ]

    _write_balance_sheet_face(
        sheet,
        entity=SimpleNamespace(name="Comparative Entity", constitution="PROPRIETORSHIP"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={"non_current_liabilities_total_cy": 0},
    )

    assert sheet["F14"].value == 30.0
    assert sheet["F16"].value == 40.0
    assert sheet["F22"].value == 50.0
    assert sheet["F29"].value == 100.0
    assert sheet["F30"].value == 60.0
    assert sheet["F31"].value == 20.0


def test_cash_flow_sheet_is_created_when_statement_exists() -> None:
    workbook = Workbook()
    workbook.active.title = "Note"

    _write_cash_flow_sheet(
        workbook,
        entity=SimpleNamespace(name="Cash Flow Entity"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        cash_flow={
            "operating_activities": 1000,
            "investing_activities": -250,
            "financing_activities": 500,
            "net_change_in_cash": 1250,
        },
        rounding_label="Amount in Rs.",
    )

    sheet = workbook["Cash Flow Statement"]
    assert sheet["A1"].value == "Name of the Non-Corporate Entity Cash Flow Entity"
    assert sheet["A2"].value == "Cash Flow Statement for the year ended 31 March 2026"
    assert sheet["D3"].value == "(Amount in Rs.)"
    assert sheet["D8"].value == 1000.0
    assert sheet["D11"].value == 1250.0


def test_profit_loss_face_uses_current_note_21_and_22_keys() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()
    notes["note_21"]["material_consumed_total_cy"] = 1200
    notes["note_21"]["purchases_of_stock_in_trade"] = {"total_cy": 4500}
    notes["note_22"]["change_in_inventory_cy"] = -200

    _write_profit_loss_face(
        sheet,
        entity=SimpleNamespace(name="NCE Test"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={
            "partners_remuneration_cy": 0,
            "current_tax_cy": 0,
            "deferred_tax_cy": 0,
        },
    )

    assert sheet["D11"].value == 1200.0
    assert sheet["D12"].value == 4500.0
    assert sheet["D13"].value == -200.0


def test_canonical_profit_loss_uses_same_inventory_change_key_as_workbook() -> None:
    notes = _minimal_notes()
    notes["note_21"]["total_cy"] = 100
    notes["note_22"]["change_in_inventory_cy"] = -20

    statements = _statements_payload(notes, cash_flow_included=False)

    assert statements["profit_and_loss"]["total_expenses_cy"] == 80.0


def test_statement_payload_falls_back_to_note_totals_when_detail_schedules_are_missing() -> None:
    notes = _minimal_notes()
    notes["note_3"] = {
        "total_cy": 100,
        "note_3a": {"total_closing_cy": 100},
        "note_3b": {"total_closing_cy": 0},
    }
    notes["note_4"] = {"total_cy": 0}
    notes["note_5"] = {"total_cy": 50, "long_term_total_cy": 0, "short_term_total_cy": 0}
    notes["note_11"] = {
        "total_cy": -75,
        "tangible_assets": {"total": {"net_block_cy": 0}},
        "intangible_assets": {"total": {"net_block_cy": 0}},
        "cwip": {"closing_cy": 0},
        "intangible_assets_under_development": {"closing_cy": 0},
    }
    notes["note_16"] = {"total_cy": -25, "net_total_cy": 0}
    notes["note_15"] = {"total_cy": -5, "inventory_breakup": {"total_cy": 0}}

    statements = _statements_payload(notes, cash_flow_included=False)

    assert statements["balance_sheet"]["non_current_liabilities_total_cy"] == 50.0
    assert statements["balance_sheet"]["non_current_assets_total_cy"] == 75.0
    assert statements["balance_sheet"]["current_assets_total_cy"] == 30.0


def test_statement_payload_derives_draft_cash_flow_from_cash_note_when_schedule_is_blank() -> None:
    notes = _minimal_notes()
    notes["note_17"] = {
        "total_cy": -1500,
        "cash_and_cash_equivalents": {"total_cy": -1500},
        "other_bank_balances": {"total_cy": 0},
    }

    statements = _statements_payload(
        notes,
        cash_flow_included=True,
        cash_flow_statement={
            "operating_activities": 0,
            "investing_activities": 0,
            "financing_activities": 0,
            "net_change_in_cash": 0,
        },
    )

    assert statements["cash_flow"] == {
        "operating_activities": 1500.0,
        "investing_activities": 0.0,
        "financing_activities": 0.0,
        "net_change_in_cash": 1500.0,
        "net_change_in_cash_py": None,
    }


def test_statement_payload_derives_tax_and_remuneration_from_note_data() -> None:
    notes = _minimal_notes()
    notes["note_3"] = {
        "total_cy": 100000,
        "note_3a": {
            "total_closing_cy": 100000,
            "partners": [{"name": "Partner A", "remuneration": 12000}],
        },
        "note_3b": {
            "total_closing_cy": 0,
            "partners": [{"name": "Partner B", "remuneration": 8000}],
        },
    }
    notes["note_19"] = {"total_cy": -100000}
    notes["note_8"] = {
        "buckets": {
            "long_term": {"income_tax": 5000},
            "short_term": {"income_tax": 1500},
        }
    }
    notes["note_6"] = {
        "net_deferred_tax_liability_cy": 7000,
        "deferred_tax_liabilities": {"depreciation": {"opening_cy": 4000}},
        "deferred_tax_assets": {"disallowances": {"opening_cy": 1000}},
    }

    statements = _statements_payload(notes, cash_flow_included=False)

    profit_and_loss = statements["profit_and_loss"]
    assert profit_and_loss["partners_remuneration_cy"] == 20000.0
    assert profit_and_loss["profit_before_tax_cy"] == 80000.0
    assert profit_and_loss["current_tax_cy"] == 6500.0
    # Deferred tax is the movement in the net position: 7000 - (4000 - 1000).
    assert profit_and_loss["deferred_tax_cy"] == 4000.0
    assert profit_and_loss["profit_loss_for_year_cy"] == 69500.0
    # CY profit is appropriated into owners' funds by construction, not plugged.
    assert statements["balance_sheet"]["owners_funds_total_cy"] == 169500.0


def test_statement_payload_deferred_tax_first_year_charge_equals_closing() -> None:
    notes = _minimal_notes()
    notes["note_19"] = {"total_cy": -50000}
    notes["note_6"] = {"net_deferred_tax_liability_cy": 5000}

    statements = _statements_payload(notes, cash_flow_included=False)

    assert statements["profit_and_loss"]["deferred_tax_cy"] == 5000.0
    assert statements["profit_and_loss"]["profit_loss_for_year_cy"] == 45000.0


def test_statement_payload_scales_figures_and_reports_real_rounding_difference() -> None:
    notes = _minimal_notes()
    notes["note_3"] = {
        "total_cy": 100255,
        "note_3a": {"total_closing_cy": 100255},
        "note_3b": {"total_closing_cy": 0},
    }
    notes["note_17"] = {
        "total_cy": 100250,
        "cash_and_cash_equivalents": {"total_cy": 100250},
        "other_bank_balances": {"total_cy": 0},
    }

    statements = _statements_payload(notes, cash_flow_included=False, rounding_basis="THOUSANDS")

    balance_sheet = statements["balance_sheet"]
    assert balance_sheet["owners_funds_total_cy"] == 100.26
    assert balance_sheet["total_assets_cy"] == 100.25
    # The imbalance is measured on unrounded totals...
    assert balance_sheet["balance_difference_cy"] == -5.0
    # ...while the rounding residual is the scaled-totals difference.
    assert balance_sheet["rounding_difference_cy"] == -0.01


def test_profit_loss_face_hides_nil_current_and_previous_line_rows() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()

    _write_profit_loss_face(
        sheet,
        entity=SimpleNamespace(name="Nil Rows", constitution="PROPRIETORSHIP"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={
            "partners_remuneration_cy": 0,
            "current_tax_cy": 0,
            "deferred_tax_cy": 0,
        },
    )

    assert sheet.row_dimensions[6].hidden is True
    assert sheet.row_dimensions[7].hidden is True
    assert sheet.row_dimensions[30].hidden is True


def test_profit_loss_face_preserves_negative_comparative_inventory_change() -> None:
    workbook = Workbook()
    sheet = workbook.active
    notes = _minimal_notes()
    notes["note_22"]["total_py"] = -125

    _write_profit_loss_face(
        sheet,
        entity=SimpleNamespace(name="Comparative Entity", constitution="PROPRIETORSHIP"),
        engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
        canonical_notes=notes,
        statement={"partners_remuneration_cy": 0, "current_tax_cy": 0, "deferred_tax_cy": 0},
    )

    assert sheet["F13"].value == -125.0


def test_operation_profile_hides_inapplicable_goods_and_inventory_rows() -> None:
    workbook = Workbook()
    workbook.active.title = "Notes to P & L 19 to 26"
    workbook.create_sheet("Statement of P&L")
    workbook.create_sheet("Notes to BS 12 to 18")
    workbook.create_sheet("Balance Sheet")
    notes = _minimal_notes()
    notes["note_19"] = {"categories": {"sale_of_products": 0, "sale_of_services": 50000}}
    profile = {
        "operations": {
            "sells_goods": False,
            "provides_services": True,
            "has_inventory": False,
            "manufactures_goods": False,
        }
    }

    _apply_preparation_profile_visibility(workbook, profile, notes)

    assert workbook["Notes to P & L 19 to 26"].row_dimensions[6].hidden is True
    assert workbook["Notes to P & L 19 to 26"].row_dimensions[7].hidden is False
    assert workbook["Notes to BS 12 to 18"].row_dimensions[131].hidden is True
    assert workbook["Notes to P & L 19 to 26"].row_dimensions[50].hidden is True
    assert workbook["Statement of P&L"].row_dimensions[11].hidden is True
    assert workbook["Statement of P&L"].row_dimensions[13].hidden is True


def _minimal_notes() -> dict:
    notes = {f"note_{number}": {"total_cy": 0} for number in range(3, 27)}
    notes["note_3"] = {
        "note_3a": {"total_closing_cy": 0},
        "note_3b": {"total_closing_cy": 0},
    }
    notes["note_5"] = {"long_term_total_cy": 0, "short_term_total_cy": 0}
    notes["note_6"] = {"net_deferred_tax_liability_cy": 0}
    notes["note_8"] = {"buckets": {"long_term": {}, "short_term": {}}}
    notes["note_11"] = {
        "tangible_assets": {"total": {"net_block_cy": 0}},
        "intangible_assets": {"total": {"net_block_cy": 0}},
        "cwip": {"closing_cy": 0},
        "intangible_assets_under_development": {"closing_cy": 0},
    }
    notes["note_12"] = {
        "section_totals": {
            "non_current": {"total_cy": 0},
            "current": {"total_cy": 0},
        }
    }
    notes["note_13"] = {"buckets": {}}
    notes["note_15"] = {"inventory_breakup": {"total_cy": 0}}
    notes["note_16"] = {"net_total_cy": 0}
    notes["note_17"] = {
        "cash_and_cash_equivalents": {"total_cy": 0},
        "other_bank_balances": {"total_cy": 0},
    }
    notes["note_21"] = {
        "material_consumed_total_cy": 0,
        "purchases_of_stock_in_trade": {"total_cy": 0},
    }
    notes["note_22"] = {"change_in_inventory_cy": 0}
    return notes
