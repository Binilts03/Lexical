from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.application.engagement_state import build_engagement_state
from app.domain.exceptions import EntityNotFoundError
from app.persistence.models import (
    BillOutstandingRecord,
    ClassificationConfidence,
    ClassificationSource,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    LedgerClassification,
    RawIngestion,
    RawIngestionSourceFile,
    StockSummaryRecord,
    ZohoAssetReferenceRecord,
)

ROLL_FORWARD_RESET_REQUIRED_SECTIONS = {
    "note_4": ("current-year reserve/surplus movements",),
    "note_6": ("current-year deferred tax schedule",),
    "note_7": ("current-year other long-term liability balances",),
    "note_8": ("current-year provision buckets",),
    "note_9": ("current-year trade payable evidence and MSMED disclosure",),
    "note_10": ("current-year other current liability balances",),
    "note_13": ("current-year loan and advance buckets",),
    "note_14": ("current-year other non-current asset balances",),
    "note_16": ("current-year receivable ageing evidence",),
    "note_17": ("current-year cash and bank balances",),
    "note_18": ("current-year other current asset balances",),
    "note_19": ("current-year revenue lines",),
    "note_20": ("current-year other income lines",),
    "note_21": ("current-year material consumption and purchase lines",),
    "note_22": ("current-year opening and closing inventory movement",),
    "note_23": ("current-year employee benefit lines",),
    "note_24": ("current-year finance cost lines",),
    "note_25": ("current-year depreciation and amortization lines",),
    "note_26": ("current-year other expense lines and threshold disclosures",),
    "note_27": ("current-year contingency and commitment amounts",),
    "note_28": ("current-year related-party transaction and balance amounts",),
    "note_29": ("current-year events after reporting period",),
    "note_30": ("current-year segment amounts",),
}


def list_prior_engagement_candidates(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> list[dict]:
    current = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    rows = session.scalars(
        select(Engagement)
        .where(
            Engagement.tenant_id == tenant_id,
            Engagement.entity_id == current.entity_id,
            Engagement.engagement_id != current.engagement_id,
            Engagement.period_end < current.period_start,
        )
        .order_by(
            Engagement.period_end.desc(),
            case((Engagement.statement_basis == current.statement_basis, 0), else_=1),
            Engagement.created_at.desc(),
            Engagement.engagement_id,
        )
    )
    return [
        {
            "engagement_id": str(row.engagement_id),
            "period_start": row.period_start.isoformat(),
            "period_end": row.period_end.isoformat(),
            "statement_basis": row.statement_basis.value,
            "status": row.status.value,
            "is_recommended": index == 0,
        }
        for index, row in enumerate(rows)
    ]


def preview_roll_forward(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    prior_engagement_id: UUID,
) -> dict:
    current = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    prior = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=prior_engagement_id)
    _validate_roll_forward_pair(current, prior)
    prior_state = _state_record(session, tenant_id=tenant_id, engagement_id=prior_engagement_id)
    current_state = _existing_state_or_default(tenant_id=tenant_id, engagement_id=engagement_id)
    persisted_current_state = session.get(EngagementStateRecord, engagement_id)
    if persisted_current_state is not None and persisted_current_state.tenant_id == tenant_id:
        current_state = persisted_current_state
    rolled_notes = _roll_forward_notes(prior_state.notes_json or {})
    prior_source = _prior_engagement_source_manifest(
        session,
        tenant_id=tenant_id,
        prior_engagement=prior,
    )
    mapping_preview = _classification_roll_forward_preview(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        prior_engagement_id=prior_engagement_id,
    )
    compliance_source = session.get(EngagementComplianceProfile, prior_engagement_id)
    return {
        "current_engagement_id": str(engagement_id),
        "prior_engagement_id": str(prior_engagement_id),
        "will_set_comparative_source": "PRIOR_ENGAGEMENT",
        "will_set_first_year": False,
        "setup_changes": {
            "rounding_basis": {
                "from": current_state.rounding_basis,
                "to": prior_state.rounding_basis,
            },
            "is_msme": {"from": current_state.is_msme, "to": prior_state.is_msme},
            "as18_as28_exempt": {
                "from": current_state.as18_as28_exempt,
                "to": prior_state.as18_as28_exempt,
            },
            "as22_deferred_tax_exemption_availed": {
                "from": current_state.as22_deferred_tax_exemption_availed,
                "to": prior_state.as22_deferred_tax_exemption_availed,
            },
            "cash_flow_included": {
                "from": current_state.cash_flow_included,
                "to": prior_state.cash_flow_included,
            },
        },
        "notes_to_copy": sorted(rolled_notes.keys()),
        "note_schedule_sections_to_copy": sorted(rolled_notes.get("schedules", {}).keys()),
        "note_schedule_sections_requiring_current_year_update": (
            _roll_forward_reset_required_sections(rolled_notes.get("schedules", {}))
        ),
        "prior_engagement_source": prior_source,
        "classification_mapping_preview": mapping_preview,
        "compliance_profile_to_copy": compliance_source is not None,
        "current_state_will_be_mutated": False,
    }


def roll_forward_engagement(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    prior_engagement_id: UUID,
    updated_by: UUID,
) -> dict:
    current = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    prior = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=prior_engagement_id)
    _validate_roll_forward_pair(current, prior)

    current_state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    prior_state = _state_record(session, tenant_id=tenant_id, engagement_id=prior_engagement_id)

    current.prior_engagement_id = prior_engagement_id
    current_state.comparative_source = "PRIOR_ENGAGEMENT"
    current_state.rounding_basis = prior_state.rounding_basis
    current_state.is_first_year = False
    current_state.is_msme = prior_state.is_msme
    current_state.as18_as28_exempt = prior_state.as18_as28_exempt
    current_state.as22_deferred_tax_exemption_availed = (
        prior_state.as22_deferred_tax_exemption_availed
    )
    current_state.cash_flow_included = prior_state.cash_flow_included
    rolled_notes = _roll_forward_notes(prior_state.notes_json or {})
    rolled_notes["prior_engagement_source"] = _prior_engagement_source_manifest(
        session,
        tenant_id=tenant_id,
        prior_engagement=prior,
    )
    current_state.notes_json = rolled_notes
    current_state.updated_by = updated_by

    _roll_forward_compliance(session, tenant_id, engagement_id, prior_engagement_id, updated_by)
    _roll_forward_classifications(session, tenant_id, engagement_id, prior_engagement_id)
    session.commit()
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


def _validate_roll_forward_pair(current: Engagement, prior: Engagement) -> None:
    if current.entity_id != prior.entity_id:
        raise ValueError("Prior engagement must belong to the same entity.")
    if prior.period_end >= current.period_start:
        raise ValueError("Prior engagement period must end before the current period starts.")


def _classification_roll_forward_preview(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    prior_engagement_id: UUID,
) -> dict:
    prior_count = session.scalar(
        select(func.count())
        .select_from(LedgerClassification)
        .where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == prior_engagement_id,
            LedgerClassification.confirmed.is_(True),
        )
    )
    current_rows = list(
        session.scalars(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
            )
        )
    )
    prior_rows = session.scalars(
        select(LedgerClassification).where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == prior_engagement_id,
            LedgerClassification.confirmed.is_(True),
        )
    )
    prior_by_name = {row.ledger_name.casefold(): row for row in prior_rows}
    matches = []
    unmatched_current = []
    for current in current_rows:
        prior = prior_by_name.get(current.ledger_name.casefold())
        if prior is None:
            unmatched_current.append(current.ledger_name)
            continue
        matches.append(
            {
                "ledger_name": current.ledger_name,
                "from_icai_note": current.icai_note,
                "to_icai_note": prior.icai_note,
                "to_icai_subclassification": prior.icai_subclassification,
            }
        )
    return {
        "prior_confirmed_mapping_count": int(prior_count or 0),
        "current_mapping_count": len(current_rows),
        "matched_mapping_count": len(matches),
        "unmatched_current_ledgers": unmatched_current,
        "matches": matches,
    }


def _roll_forward_notes(notes_json: dict) -> dict:
    rolled = {
        "note_1": deepcopy(notes_json.get("note_1", {})),
        "note_2": deepcopy(notes_json.get("note_2", {})),
    }
    rolled["note_1"].pop("reporting_period_text", None)
    schedules = deepcopy(notes_json.get("schedules", {}))
    rolled["schedules"] = {}
    for note_key in sorted(schedules):
        handler = _roll_forward_note_handler(note_key)
        if handler is not None:
            rolled["schedules"][note_key] = handler(schedules[note_key])
    return rolled


def _roll_forward_reset_required_sections(schedules: object) -> dict[str, list[str]]:
    if not isinstance(schedules, dict):
        return {}
    return {
        note_key: list(ROLL_FORWARD_RESET_REQUIRED_SECTIONS[note_key])
        for note_key in sorted(schedules)
        if note_key in ROLL_FORWARD_RESET_REQUIRED_SECTIONS
    }


def _roll_forward_note_handler(note_key: str):
    return {
        "note_3": _roll_forward_note_3,
        "note_4": _roll_forward_note_4,
        "note_5": _roll_forward_note_5,
        "note_6": _roll_forward_note_6,
        "note_7": _roll_forward_note_7,
        "note_8": _roll_forward_note_8,
        "note_9": _roll_forward_note_9,
        "note_10": _roll_forward_note_10,
        "note_11": _roll_forward_note_11,
        "note_12": _roll_forward_note_12,
        "note_13": _roll_forward_note_13,
        "note_14": _roll_forward_note_14,
        "note_15": _roll_forward_note_15,
        "note_16": _roll_forward_note_16,
        "note_17": _roll_forward_note_17,
        "note_18": _roll_forward_note_18,
        "note_19": _roll_forward_note_19,
        "note_20": _roll_forward_note_20,
        "note_21": _roll_forward_note_21,
        "note_22": _roll_forward_note_22,
        "note_23": _roll_forward_note_23,
        "note_24": _roll_forward_note_24,
        "note_25": _roll_forward_note_25,
        "note_26": _roll_forward_note_26,
        "note_27": _roll_forward_note_27,
        "note_28": _roll_forward_note_28,
        "note_29": _roll_forward_note_29,
        "note_30": _roll_forward_note_30,
    }.get(note_key)


def _prior_engagement_source_manifest(
    session: Session,
    *,
    tenant_id: UUID,
    prior_engagement: Engagement,
) -> dict:
    ingestions = list(
        session.scalars(
            select(RawIngestion)
            .where(
                RawIngestion.tenant_id == tenant_id,
                RawIngestion.engagement_id == prior_engagement.engagement_id,
            )
            .order_by(RawIngestion.imported_at, RawIngestion.ingestion_id)
        )
    )
    source_files = list(
        session.scalars(
            select(RawIngestionSourceFile)
            .where(
                RawIngestionSourceFile.tenant_id == tenant_id,
                RawIngestionSourceFile.engagement_id == prior_engagement.engagement_id,
            )
            .order_by(RawIngestionSourceFile.file_role, RawIngestionSourceFile.file_name)
        )
    )
    files_by_ingestion: dict[UUID, list[RawIngestionSourceFile]] = {}
    for source_file in source_files:
        files_by_ingestion.setdefault(source_file.ingestion_id, []).append(source_file)
    return {
        "engagement_id": str(prior_engagement.engagement_id),
        "period_start": prior_engagement.period_start.isoformat(),
        "period_end": prior_engagement.period_end.isoformat(),
        "source_packages": [
            _prior_source_package_payload(
                ingestion,
                files_by_ingestion.get(ingestion.ingestion_id, []),
            )
            for ingestion in ingestions
        ],
        "schedule_evidence": _prior_schedule_evidence_payload(
            session,
            tenant_id=tenant_id,
            prior_engagement_id=prior_engagement.engagement_id,
        ),
    }


def _prior_source_package_payload(
    ingestion: RawIngestion,
    source_files: list[RawIngestionSourceFile],
) -> dict:
    return {
        "import_id": str(ingestion.ingestion_id),
        "format": ingestion.source_channel.value,
        "file_name": ingestion.file_name,
        "object_key": ingestion.object_key,
        "sha256_hex": ingestion.sha256_hex,
        "byte_size": ingestion.byte_size,
        "source_files": [
            {
                "file_role": source_file.file_role,
                "file_name": source_file.file_name,
                "object_key": source_file.object_key,
                "sha256_hex": source_file.sha256_hex,
                "byte_size": source_file.byte_size,
                "is_primary": source_file.is_primary,
            }
            for source_file in source_files
        ],
    }


def _prior_schedule_evidence_payload(
    session: Session,
    *,
    tenant_id: UUID,
    prior_engagement_id: UUID,
) -> dict:
    receivables = _prior_bill_rows(
        session,
        tenant_id=tenant_id,
        prior_engagement_id=prior_engagement_id,
        direction="RECEIVABLE",
    )
    payables = _prior_bill_rows(
        session,
        tenant_id=tenant_id,
        prior_engagement_id=prior_engagement_id,
        direction="PAYABLE",
    )
    stock_items = list(
        session.scalars(
            select(StockSummaryRecord).where(
                StockSummaryRecord.tenant_id == tenant_id,
                StockSummaryRecord.engagement_id == prior_engagement_id,
            )
        )
    )
    asset_references = list(
        session.scalars(
            select(ZohoAssetReferenceRecord).where(
                ZohoAssetReferenceRecord.tenant_id == tenant_id,
                ZohoAssetReferenceRecord.engagement_id == prior_engagement_id,
            )
        )
    )
    return {
        "note_9_trade_payables": _bill_evidence_summary(payables),
        "note_16_trade_receivables": _bill_evidence_summary(receivables),
        "note_15_inventories": {
            "source_item_count": len(stock_items),
            "opening_value_total": float(
                sum((_decimal(row.opening_value) for row in stock_items), Decimal("0.00"))
            ),
            "closing_value_total": float(
                sum((_decimal(row.closing_value) for row in stock_items), Decimal("0.00"))
            ),
        },
        "note_11_fixed_assets": {
            "source_asset_count": len(asset_references),
            "purchase_price_total": float(
                sum(
                    (_decimal(row.purchase_price) for row in asset_references),
                    Decimal("0.00"),
                )
            ),
            "current_value_total": float(
                sum(
                    (_decimal(row.current_value) for row in asset_references),
                    Decimal("0.00"),
                )
            ),
        },
    }


def _prior_bill_rows(
    session: Session,
    *,
    tenant_id: UUID,
    prior_engagement_id: UUID,
    direction: str,
) -> list[BillOutstandingRecord]:
    return list(
        session.scalars(
            select(BillOutstandingRecord).where(
                BillOutstandingRecord.tenant_id == tenant_id,
                BillOutstandingRecord.engagement_id == prior_engagement_id,
                BillOutstandingRecord.direction == direction,
            )
        )
    )


def _bill_evidence_summary(rows: list[BillOutstandingRecord]) -> dict:
    return {
        "source_bill_count": len(rows),
        "outstanding_total": float(
            sum((_decimal(row.outstanding_amount) for row in rows), Decimal("0.00"))
        ),
        "source_channels": sorted({row.source_channel for row in rows if row.source_channel}),
        "ageing_buckets": sorted({row.ageing_bucket for row in rows if row.ageing_bucket}),
    }


def _decimal(value: object) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value))


def _roll_forward_note_4(note_4: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_4)


def _roll_forward_note_6(note_6: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_6)


def _roll_forward_note_7(note_7: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_7)


def _roll_forward_note_8(note_8: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_8)


def _roll_forward_note_9(note_9: dict) -> dict:
    return _strip_current_source_evidence(_roll_forward_current_to_prior_schedule(note_9))


def _roll_forward_note_10(note_10: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_10)


def _roll_forward_note_3(note_3: dict) -> dict:
    return {
        key: _roll_forward_owner_account(note_3.get(key, {}))
        for key in ("note_3a", "note_3b")
        if isinstance(note_3.get(key), dict)
    }


def _roll_forward_owner_account(schedule: dict) -> dict:
    partners = [
        _roll_forward_owner_row(row)
        for row in schedule.get("partners", [])
        if isinstance(row, dict)
    ]
    return {
        "partners": partners,
        "total_closing_cy": sum(float(row.get("closing_balance", 0)) for row in partners),
        "total_closing_py": float(schedule.get("total_closing_cy") or 0),
    }


def _roll_forward_owner_row(row: dict) -> dict:
    closing_balance = float(row.get("closing_balance") or 0)
    return {
        "name": row.get("name", ""),
        "profit_share_pct": float(row.get("profit_share_pct") or 0),
        "opening_balance": closing_balance,
        "capital_introduced": 0,
        "remuneration": 0,
        "interest": 0,
        "withdrawals": 0,
        "share_of_profit_loss": 0,
        "closing_balance": closing_balance,
        "py_opening_balance": row.get("opening_balance"),
        "py_capital_introduced": row.get("capital_introduced"),
        "py_remuneration": row.get("remuneration"),
        "py_interest": row.get("interest"),
        "py_withdrawals": row.get("withdrawals"),
        "py_share_of_profit_loss": row.get("share_of_profit_loss"),
        "py_closing_balance": closing_balance,
    }


def _roll_forward_note_5(note_5: dict) -> dict:
    borrowings = [
        _roll_forward_borrowing_row(row)
        for row in note_5.get("borrowings", [])
        if isinstance(row, dict)
    ]
    rolled = deepcopy(note_5)
    rolled["borrowings"] = borrowings
    return rolled


def _roll_forward_borrowing_row(row: dict) -> dict:
    rolled = deepcopy(row)
    current_amount = float(row.get("amount_cy") or 0)
    rolled["amount_py"] = current_amount
    rolled.setdefault("amount_cy", current_amount)
    return rolled


def _roll_forward_note_11(note_11: dict) -> dict:
    tangible_assets = note_11.get("tangible_assets", {})
    intangible_assets = note_11.get("intangible_assets", {})
    rolled: dict[str, object] = {}
    if isinstance(tangible_assets, dict):
        rolled["tangible_assets"] = _roll_forward_asset_schedule(tangible_assets)
    if isinstance(intangible_assets, dict):
        rolled["intangible_assets"] = _roll_forward_asset_schedule(intangible_assets)
    for key in ("cwip", "intangible_assets_under_development"):
        row = note_11.get(key)
        if isinstance(row, dict):
            rolled[key] = _roll_forward_capital_work_in_progress(row)
    return rolled


def _roll_forward_asset_schedule(schedule: dict) -> dict:
    return {
        key: _roll_forward_asset_block(value)
        for key, value in schedule.items()
        if key != "total" and isinstance(value, dict)
    }


def _roll_forward_asset_block(block: dict) -> dict:
    gross_closing = float(block.get("gross_block_closing_cy") or 0)
    depn_closing = float(block.get("depn_closing_cy") or 0)
    return {
        "gross_block_opening_cy": gross_closing,
        "gross_block_additions_cy": 0,
        "gross_block_deductions_cy": 0,
        "gross_block_opening_py": block.get("gross_block_opening_cy"),
        "gross_block_additions_py": block.get("gross_block_additions_cy"),
        "gross_block_deductions_py": block.get("gross_block_deductions_cy"),
        "gross_block_closing_py": gross_closing,
        "depn_opening_cy": depn_closing,
        "depn_charge_cy": 0,
        "depn_deductions_cy": 0,
        "depn_opening_py": block.get("depn_opening_cy"),
        "depn_charge_py": block.get("depn_charge_cy"),
        "depn_deductions_py": block.get("depn_deductions_cy"),
        "depn_closing_py": depn_closing,
        "net_block_py": float(block.get("net_block_cy") or gross_closing - depn_closing),
    }


def _roll_forward_capital_work_in_progress(row: dict) -> dict:
    closing = float(row.get("closing_cy") or 0)
    return {
        "opening_cy": closing,
        "opening_py": row.get("opening_cy"),
        "additions_cy": 0,
        "additions_py": row.get("additions_cy"),
        "capitalized_cy": 0,
        "capitalized_py": row.get("capitalized_cy"),
        "closing_py": closing,
    }


def _roll_forward_note_12(note_12: dict) -> dict:
    investments = [
        _roll_forward_investment_row(row)
        for row in note_12.get("investments", [])
        if isinstance(row, dict)
    ]
    rolled = deepcopy(note_12)
    rolled["investments"] = investments
    if isinstance(rolled.get("aggregate_disclosures"), dict):
        rolled["aggregate_disclosures"] = _roll_forward_investment_disclosures(
            rolled["aggregate_disclosures"]
        )
    return rolled


def _roll_forward_investment_row(row: dict) -> dict:
    rolled = deepcopy(row)
    rolled["book_value_py"] = float(row.get("book_value_cy") or 0)
    if row.get("units_cy") is not None:
        rolled["units_py"] = row.get("units_cy")
    rolled.setdefault("book_value_cy", float(row.get("book_value_cy") or 0))
    return rolled


def _roll_forward_investment_disclosures(disclosures: dict) -> dict:
    rolled = deepcopy(disclosures)
    for key in (
        "quoted_amount",
        "quoted_market_value",
        "unquoted_amount",
        "provision_for_diminution",
    ):
        current_key = f"{key}_cy"
        previous_key = f"{key}_py"
        if current_key in disclosures:
            rolled[previous_key] = disclosures[current_key]
    return rolled


def _roll_forward_note_13(note_13: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_13)


def _roll_forward_note_14(note_14: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_14)


def _roll_forward_note_15(note_15: dict) -> dict:
    rolled = deepcopy(note_15)
    raw_breakup = note_15.get("inventory_breakup", {})
    if isinstance(raw_breakup, dict):
        rolled["inventory_breakup"] = _roll_forward_inventory_breakup(raw_breakup)
    return rolled


def _roll_forward_note_16(note_16: dict) -> dict:
    return _strip_current_source_evidence(_roll_forward_current_to_prior_schedule(note_16))


def _roll_forward_note_17(note_17: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_17)


def _roll_forward_note_18(note_18: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_18)


def _roll_forward_note_19(note_19: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_19)


def _roll_forward_note_20(note_20: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_20)


def _roll_forward_note_21(note_21: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_21)


def _roll_forward_note_22(note_22: dict) -> dict:
    return _strip_current_source_evidence(_roll_forward_current_to_prior_schedule(note_22))


def _roll_forward_note_23(note_23: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_23)


def _roll_forward_note_24(note_24: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_24)


def _roll_forward_note_25(note_25: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_25)


def _roll_forward_note_26(note_26: dict) -> dict:
    return _roll_forward_current_to_prior_schedule(note_26)


def _roll_forward_inventory_breakup(raw_breakup: dict) -> dict:
    raw_categories = raw_breakup.get("categories", {})
    categories = {}
    if isinstance(raw_categories, dict):
        for category, amounts in raw_categories.items():
            if not isinstance(amounts, dict):
                continue
            current_year = amounts.get("current_year")
            categories[category] = {
                "current_year": current_year,
                "previous_year": current_year,
            }
    return {
        "categories": categories,
        "other_description": str(raw_breakup.get("other_description") or "").strip(),
    }


def _roll_forward_current_to_prior_schedule(value: object) -> object:
    if isinstance(value, list):
        return [_roll_forward_current_to_prior_schedule(row) for row in value]
    if not isinstance(value, dict):
        return deepcopy(value)

    rolled: dict = {}
    for key, item in value.items():
        if key.endswith("_py"):
            continue
        if key.endswith("_cy"):
            rolled[key] = _cleared_current_period_value(item)
            rolled[f"{key[:-3]}_py"] = deepcopy(item)
            continue
        rolled[key] = _roll_forward_current_to_prior_schedule(item)
    return rolled


def _strip_current_source_evidence(value: object) -> object:
    source_keys = {
        "source_bill_count",
        "source_bills",
        "source_item_count",
        "source_items",
        "source_asset_count",
        "source_assets",
    }
    if isinstance(value, list):
        return [_strip_current_source_evidence(item) for item in value]
    if not isinstance(value, dict):
        return value
    return {
        key: _strip_current_source_evidence(item)
        for key, item in value.items()
        if key not in source_keys
    }


def _cleared_current_period_value(value: object) -> object:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float | Decimal):
        return 0
    if isinstance(value, str):
        return ""
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {}
    return None


def _roll_forward_disclosure_note(note_key: str, schedule: dict) -> dict:
    if note_key == "note_27":
        return _roll_forward_note_27(schedule)
    if note_key == "note_28":
        return _roll_forward_note_28(schedule)
    if note_key == "note_29":
        return _roll_forward_note_29(schedule)
    if note_key == "note_30":
        return _roll_forward_note_30(schedule)
    return {}


def _roll_forward_note_27(schedule: dict) -> dict:
    details = deepcopy(schedule.get("contingent_liabilities_details", {}))
    if not isinstance(details, dict):
        details = {}
    return {
        "contingent_liabilities_details": {
            **details,
            "claims_not_acknowledged": _roll_forward_amount_rows(
                details.get("claims_not_acknowledged", []),
            ),
            "guarantees_given": _roll_forward_amount_rows(details.get("guarantees_given", [])),
            "other_contingent_liabilities": _roll_forward_amount_rows(
                details.get("other_contingent_liabilities", []),
            ),
            "capital_commitments": _roll_forward_amount_rows(
                details.get("capital_commitments", []),
            ),
            "other_commitments": _roll_forward_amount_rows(
                details.get("other_commitments", []),
            ),
        }
    }


def _roll_forward_note_28(schedule: dict) -> dict:
    details = deepcopy(schedule.get("related_party_details", {}))
    if not isinstance(details, dict):
        details = {}
    return {
        "related_party_details": {
            **details,
            "transactions": [
                _roll_forward_related_party_transaction(row)
                for row in details.get("transactions", [])
                if isinstance(row, dict)
            ],
            "outstanding_balances": _roll_forward_amount_rows(
                details.get("outstanding_balances", []),
            ),
            "doubtful_debt_provisions": _roll_forward_amount_rows(
                details.get("doubtful_debt_provisions", []),
            ),
            "write_offs": _roll_forward_amount_rows(details.get("write_offs", [])),
        }
    }


def _roll_forward_note_29(schedule: dict) -> dict:
    details = deepcopy(schedule.get("events_after_reporting_period", {}))
    if not isinstance(details, dict):
        details = {}
    return {
        "events_after_reporting_period": {
            **details,
            "applicable": False,
            "no_events": False,
            "adjusting_events": [],
            "non_adjusting_events": [],
            "prior_year_events": {
                "adjusting_events": deepcopy(details.get("adjusting_events", [])),
                "non_adjusting_events": deepcopy(details.get("non_adjusting_events", [])),
            },
        }
    }


def _roll_forward_note_30(schedule: dict) -> dict:
    details = deepcopy(schedule.get("segment_information", {}))
    if not isinstance(details, dict):
        details = {}
    return {
        "segment_information": {
            **details,
            "segments": [
                {
                    **row,
                    "revenue_py": row.get("revenue_cy"),
                    "result_py": row.get("result_cy"),
                    "assets_py": row.get("assets_cy"),
                    "liabilities_py": row.get("liabilities_cy"),
                    "revenue_cy": 0,
                    "result_cy": 0,
                    "assets_cy": 0,
                    "liabilities_cy": 0,
                }
                for row in details.get("segments", [])
                if isinstance(row, dict)
            ],
        }
    }


def _roll_forward_amount_rows(rows: object) -> list[dict]:
    return [
        {**row, "amount_py": row.get("amount_cy"), "amount_cy": 0}
        for row in rows
        if isinstance(row, dict)
    ]


def _roll_forward_related_party_transaction(row: dict) -> dict:
    return {**row, "amount_py": row.get("amount_cy"), "amount_cy": 0}


def _roll_forward_compliance(
    session: Session,
    tenant_id: UUID,
    engagement_id: UUID,
    prior_engagement_id: UUID,
    updated_by: UUID,
) -> None:
    prior = session.get(EngagementComplianceProfile, prior_engagement_id)
    if prior is None or prior.tenant_id != tenant_id:
        return
    current = session.get(EngagementComplianceProfile, engagement_id)
    if current is None:
        current = EngagementComplianceProfile(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            updated_by=updated_by,
        )
        session.add(current)
    current.entity_signatory_name = prior.entity_signatory_name
    current.entity_signatory_designation = prior.entity_signatory_designation
    current.entity_signing_place = prior.entity_signing_place
    current.entity_signing_date = None
    current.ca_name = prior.ca_name
    current.ca_membership_number = prior.ca_membership_number
    current.firm_registration_number = prior.firm_registration_number
    current.ca_signing_place = prior.ca_signing_place
    current.ca_signing_date = None
    current.udin = None
    current.msme_no_amounts_due = prior.msme_no_amounts_due
    current.msme_principal_outstanding = 0
    current.msme_interest_outstanding = 0
    current.updated_by = updated_by


def _roll_forward_classifications(
    session: Session,
    tenant_id: UUID,
    engagement_id: UUID,
    prior_engagement_id: UUID,
) -> None:
    prior_rows = session.scalars(
        select(LedgerClassification).where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == prior_engagement_id,
            LedgerClassification.confirmed.is_(True),
        )
    )
    prior_by_name = {row.ledger_name.casefold(): row for row in prior_rows}
    current_rows = session.scalars(
        select(LedgerClassification).where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == engagement_id,
        )
    )
    for current in current_rows:
        prior = prior_by_name.get(current.ledger_name.casefold())
        if prior is None:
            continue
        current.icai_note = prior.icai_note
        current.icai_subclassification = prior.icai_subclassification
        current.confidence = ClassificationConfidence.HIGH
        current.classification_source = ClassificationSource.PRIOR_YEAR
        current.confirmed = False
        current.requires_review = True
        current.reason = (
            "Rolled forward from prior-year confirmed mapping; current-year review required."
        )


def _scoped_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> Engagement:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement not found.")
    return engagement


def _state_record(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> EngagementStateRecord:
    state = session.get(EngagementStateRecord, engagement_id)
    if state is not None:
        return state
    state = EngagementStateRecord(
        engagement_id=engagement_id,
        tenant_id=tenant_id,
        comparative_source="NONE",
        rounding_basis="FULL_RUPEES",
        is_first_year=False,
        is_msme=False,
        as18_as28_exempt=False,
        as22_deferred_tax_exemption_availed=False,
        cash_flow_included=False,
        notes_json={},
    )
    session.add(state)
    session.flush()
    return state


def _existing_state_or_default(
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> EngagementStateRecord:
    return EngagementStateRecord(
        engagement_id=engagement_id,
        tenant_id=tenant_id,
        comparative_source="NONE",
        rounding_basis="FULL_RUPEES",
        is_first_year=False,
        is_msme=False,
        as18_as28_exempt=False,
        as22_deferred_tax_exemption_availed=False,
        cash_flow_included=False,
        notes_json={},
    )
