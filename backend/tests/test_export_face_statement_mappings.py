from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from openpyxl import Workbook

from app.application.export_generation import (
    _apply_preparation_profile_visibility,
    _write_balance_sheet_face,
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
            "trades_goods": False,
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
    notes = {
        f"note_{number}": {"total_cy": 0}
        for number in range(3, 27)
    }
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
