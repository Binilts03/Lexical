"""
Trace the exact source of the 3,381,744.06 imbalance by comparing
raw classified sums to the engine's balance sheet note-by-note.
"""
import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.persistence.session import get_session_factory
from app.persistence.models import EngagementStateRecord, LedgerClassification
from app.application.engagement_state import build_engagement_state, _decimal_value, _abs_note_total, _bucket_total, _asset_net_block, _loan_advance_bucket_total
from sqlalchemy import select


def main():
    with get_session_factory()() as session:
        stmt = (
            select(EngagementStateRecord)
            .order_by(EngagementStateRecord.updated_at.desc())
            .limit(1)
        )
        rec = session.scalar(stmt)
        if not rec:
            return

        # Get classified sums by note number
        cls_stmt = select(LedgerClassification).where(
            LedgerClassification.engagement_id == rec.engagement_id
        )
        classifications = list(session.scalars(cls_stmt))
        
        raw_by_note = {}
        for c in classifications:
            note = c.icai_note
            note_num = None
            for i in range(3, 27):
                if note.startswith(f"NOTE_{i}"):
                    note_num = i
                    break
            if note_num:
                raw_by_note.setdefault(note_num, Decimal("0"))
                raw_by_note[note_num] += c.closing_balance

        state = build_engagement_state(
            session, tenant_id=rec.tenant_id, engagement_id=rec.engagement_id
        )
        notes = state["notes"]
        bs = state["statements"]["balance_sheet"]

        print("=" * 80)
        print("Note-by-note comparison: Raw DB Sum vs Engine's Balance Sheet contribution")
        print("=" * 80)
        
        # LIABILITIES
        print("\n--- LIABILITIES ---")
        
        # Note 3: Capital
        raw3 = raw_by_note.get(3, Decimal("0"))
        eng3 = _abs_note_total(notes["note_3"])
        print(f"Note 3 Capital:    Raw={raw3:>15}  Engine abs_total={eng3:>15}  diff={eng3 - abs(raw3):>10}")
        
        # Note 4: Reserves
        raw4 = raw_by_note.get(4, Decimal("0"))
        eng4 = _abs_note_total(notes["note_4"])
        print(f"Note 4 Reserves:   Raw={raw4:>15}  Engine abs_total={eng4:>15}  diff={eng4 - abs(raw4):>10}")

        # Profit/Loss
        pnl = state["statements"]["profit_and_loss"]
        profit = Decimal(str(pnl["profit_loss_for_year_cy"]))
        print(f"Profit for year:                                          {profit:>15}")

        # Note 5: Borrowings
        raw5 = raw_by_note.get(5, Decimal("0"))
        note5 = notes["note_5"]
        eng5_lt = _decimal_value(note5.get("long_term_total_cy"))
        eng5_st = _decimal_value(note5.get("short_term_total_cy"))
        if eng5_lt == 0 and eng5_st == 0:
            eng5_lt = _abs_note_total(note5)
        print(f"Note 5 Borrowings: Raw={raw5:>15}  Engine LT={eng5_lt:>15} ST={eng5_st:>15}  total={eng5_lt + eng5_st:>15}  diff={eng5_lt + eng5_st - abs(raw5):>10}")

        # Note 6
        raw6 = raw_by_note.get(6, Decimal("0"))
        deferred_tax_net = _decimal_value(notes["note_6"].get("net_deferred_tax_liability_cy"))
        eng6 = max(deferred_tax_net, Decimal("0"))
        print(f"Note 6 Def Tax:    Raw={raw6:>15}  Engine={eng6:>15}  diff={eng6 - abs(raw6):>10}")

        # Note 7
        raw7 = raw_by_note.get(7, Decimal("0"))
        eng7 = _abs_note_total(notes["note_7"])
        print(f"Note 7 Other LTL:  Raw={raw7:>15}  Engine={eng7:>15}  diff={eng7 - abs(raw7):>10}")

        # Note 8 provisions
        raw8 = raw_by_note.get(8, Decimal("0"))
        eng8_lt = _bucket_total(notes["note_8"], "long_term")
        eng8_st = _bucket_total(notes["note_8"], "short_term")
        print(f"Note 8 Provisions: Raw={raw8:>15}  Engine LT={eng8_lt:>15} ST={eng8_st:>15}  total={eng8_lt + eng8_st:>15}  diff={eng8_lt + eng8_st - abs(raw8):>10}")

        # Note 9
        raw9 = raw_by_note.get(9, Decimal("0"))
        eng9 = _abs_note_total(notes["note_9"])
        print(f"Note 9 Trade Pay:  Raw={raw9:>15}  Engine={eng9:>15}  diff={eng9 - abs(raw9):>10}")

        # Note 10
        raw10 = raw_by_note.get(10, Decimal("0"))
        eng10 = _abs_note_total(notes["note_10"])
        print(f"Note 10 Other CL:  Raw={raw10:>15}  Engine={eng10:>15}  diff={eng10 - abs(raw10):>10}")

        # ASSETS
        print("\n--- ASSETS ---")
        
        # Note 11
        raw11 = raw_by_note.get(11, Decimal("0"))
        note11 = notes["note_11"]
        eng11_tangible = _asset_net_block(note11, "tangible_assets")
        eng11_intangible = _asset_net_block(note11, "intangible_assets")
        eng11_cwip = _decimal_value(note11.get("cwip", {}).get("closing_cy"))
        eng11_iaud = _decimal_value(note11.get("intangible_assets_under_development", {}).get("closing_cy"))
        eng11_net_block = eng11_tangible + eng11_intangible + eng11_cwip + eng11_iaud
        eng11_abs = _abs_note_total(note11)
        eng11 = eng11_net_block if eng11_net_block != 0 else eng11_abs
        print(f"Note 11 PPE:       Raw={raw11:>15}  Engine={eng11:>15}  diff={eng11 - abs(raw11):>10}")

        # Note 12
        raw12 = raw_by_note.get(12, Decimal("0"))
        note12 = notes["note_12"]
        eng12_nc = _decimal_value(note12.get("section_totals", {}).get("non_current", {}).get("total_cy"))
        eng12_cur = _decimal_value(note12.get("section_totals", {}).get("current", {}).get("total_cy"))
        print(f"Note 12 Invest:    Raw={raw12:>15}  Engine NC={eng12_nc:>15} Cur={eng12_cur:>15}  diff={eng12_nc + eng12_cur - abs(raw12):>10}")

        # Note 13
        raw13 = raw_by_note.get(13, Decimal("0"))
        eng13_lt = _loan_advance_bucket_total(notes["note_13"], "long_term")
        eng13_st = _loan_advance_bucket_total(notes["note_13"], "short_term")
        print(f"Note 13 L&A:       Raw={raw13:>15}  Engine LT={eng13_lt:>15} ST={eng13_st:>15}  diff={eng13_lt + eng13_st - abs(raw13):>10}")

        # Note 14
        raw14 = raw_by_note.get(14, Decimal("0"))
        eng14 = _abs_note_total(notes["note_14"])
        print(f"Note 14 Other NCA: Raw={raw14:>15}  Engine={eng14:>15}  diff={eng14 - abs(raw14):>10}")

        # Note 15
        raw15 = raw_by_note.get(15, Decimal("0"))
        note15 = notes["note_15"]
        eng15_inv = _decimal_value(note15.get("inventory_breakup", {}).get("total_cy"))
        eng15_abs = _abs_note_total(note15)
        eng15 = eng15_inv if eng15_inv != 0 else eng15_abs
        print(f"Note 15 Inventory: Raw={raw15:>15}  Engine={eng15:>15}  diff={eng15 - abs(raw15):>10}")

        # Note 16
        raw16 = raw_by_note.get(16, Decimal("0"))
        note16 = notes["note_16"]
        eng16_net = _decimal_value(note16.get("net_total_cy"))
        eng16_abs = _abs_note_total(note16)
        eng16 = eng16_net if eng16_net != 0 else eng16_abs
        print(f"Note 16 Trade Rec: Raw={raw16:>15}  Engine={eng16:>15}  diff={eng16 - abs(raw16):>10}")

        # Note 17
        raw17 = raw_by_note.get(17, Decimal("0"))
        note17 = notes["note_17"]
        eng17_cash = _decimal_value(note17.get("cash_and_cash_equivalents", {}).get("total_cy"))
        eng17_other = _decimal_value(note17.get("other_bank_balances", {}).get("total_cy"))
        print(f"Note 17 Cash:      Raw={raw17:>15}  Engine cash={eng17_cash:>15} other={eng17_other:>15}  total={eng17_cash + eng17_other:>15}  diff={eng17_cash + eng17_other - abs(raw17):>10}")

        # Note 18
        raw18 = raw_by_note.get(18, Decimal("0"))
        eng18 = _abs_note_total(notes["note_18"])
        print(f"Note 18 Other CA:  Raw={raw18:>15}  Engine={eng18:>15}  diff={eng18 - abs(raw18):>10}")

        # Total up the engine's balance sheet
        engine_total_assets = eng11 + eng12_nc + eng13_lt + eng14 + abs(min(deferred_tax_net, Decimal("0"))) + eng12_cur + eng13_st + eng15 + eng16 + eng17_cash + eng17_other + eng18
        engine_total_liab = (eng3 + eng4 + profit) + (eng5_lt + eng6 + eng7 + eng8_lt) + (eng5_st + eng8_st + eng9 + eng10)
        
        print(f"\n--- SUMMARY ---")
        print(f"Engine Total Assets:      {engine_total_assets}")
        print(f"Engine Total Liabilities: {engine_total_liab}")
        print(f"Engine Difference:        {engine_total_assets - engine_total_liab}")
        print(f"\nRaw TB Assets (abs):      {abs(sum(v for k, v in raw_by_note.items() if 11 <= k <= 18))}")
        print(f"Raw TB Liabilities:       {sum(v for k, v in raw_by_note.items() if 3 <= k <= 10)}")
        print(f"Raw TB P&L profit:        {sum(v for k, v in raw_by_note.items() if 19 <= k <= 26)}")


if __name__ == "__main__":
    main()
