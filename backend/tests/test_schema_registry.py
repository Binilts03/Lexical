import pytest
from jsonschema import Draft7Validator, ValidationError
from test_exports_api import _seed_exportable_engagement, _session

from app.application.engagement_state import build_engagement_state
from app.domain.schema_registry import canonical_schema, validate_engagement_state


def test_canonical_schema_is_valid_draft7() -> None:
    schema = canonical_schema()

    Draft7Validator.check_schema(schema)

    assert schema["$id"] == "nce-engagement-state-v1"
    assert "meta" in schema["required"]
    assert "entity" in schema["required"]


def test_validate_engagement_state_rejects_incomplete_payload() -> None:
    with pytest.raises(ValidationError):
        validate_engagement_state({"meta": {}})


def test_canonical_schema_accepts_built_engagement_state_payload() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)

    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    validate_engagement_state(payload)
    assert payload["export"]["ready_for_draft"] is True
    assert payload["export"]["ready_for_final"] is False
    assert {blocker["code"] for blocker in payload["export"]["final_blockers"]} >= {
        "COMPLIANCE_PROFILE_REQUIRED",
        "ENGAGEMENT_APPROVAL_REQUIRED",
    }


@pytest.mark.parametrize(
    "policy_key",
    [
        "basis_of_preparation",
        "use_of_estimates",
        "revenue_recognition",
        "tax_policy",
        "provisions_policy",
    ],
)
def test_canonical_schema_requires_core_note_2_policy_keys(policy_key: str) -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    payload["notes"]["note_2"].pop(policy_key)

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_accepts_all_persisted_source_channels() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    base_import = dict(payload["source_data"]["import_log"][0])
    base_file = {
        "file_role": "LEDGER_MASTER",
        "file_name": "source.xml",
        "object_key": "tenants/t/engagements/e/ingestions/i/source.xml",
        "sha256_hex": "0" * 64,
        "byte_size": 1,
        "is_primary": True,
    }
    payload["source_data"]["import_log"] = [
        {
            **base_import,
            "import_id": f"source-{index}",
            "format": source_channel,
            "source_files": [
                {
                    **base_file,
                    "file_role": file_role,
                    "file_name": f"{source_channel.lower()}.{extension}",
                }
            ],
        }
        for index, (source_channel, file_role, extension) in enumerate(
            (
                ("TALLY_XML", "LEDGER_MASTER", "xml"),
                ("TALLY_XML", "TRIAL_BALANCE", "xml"),
                ("TALLY_NCE_XML", "NCE_XML", "xml"),
                ("ZOHO_API", "ZOHO_JSON", "json"),
                ("EXCEL", "EXCEL", "xlsx"),
                ("CSV", "CSV", "csv"),
            ),
            start=1,
        )
    ]

    validate_engagement_state(payload)


def test_canonical_schema_rejects_incomplete_source_file_lineage() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    payload["source_data"]["import_log"][0]["source_files"] = [
        {
            "file_role": "LEDGER_MASTER",
            "file_name": "source.xml",
            "object_key": "tenants/t/engagements/e/ingestions/i/source.xml",
            "byte_size": 1,
            "is_primary": True,
        }
    ]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_requires_trial_balance_summary() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    del payload["source_data"]["trial_balance_summary"]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_requires_source_evidence_lineage_fields() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    payload["source_data"]["trade_payables_billwise"] = [
        {
            "party_name": "Supplier",
            "bill_number": "",
            "bill_date": None,
            "due_date": None,
            "outstanding_amount": 1000,
            "ageing_days": 0,
            "ageing_bucket": "LESS_THAN_OR_EQUAL_6_MONTHS",
            "source_channel": "TALLY_XML",
            "is_msme": False,
        }
    ]
    validate_engagement_state(payload)

    del payload["source_data"]["trade_payables_billwise"][0]["source_channel"]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_rejects_unknown_bill_ageing_bucket() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    payload["source_data"]["trade_receivables_billwise"] = [
        {
            "party_name": "Customer",
            "bill_number": "A-1",
            "bill_date": None,
            "due_date": None,
            "outstanding_amount": 1000,
            "ageing_days": 0,
            "ageing_bucket": "NOT_DUE",
            "source_channel": "TALLY_XML",
            "is_secured": False,
            "is_doubtful": False,
        }
    ]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_accepts_excel_csv_bill_source_evidence_channel() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    payload["source_data"]["trade_receivables_billwise"] = [
        {
            "party_name": "Customer",
            "bill_number": "A-1",
            "bill_date": None,
            "due_date": None,
            "outstanding_amount": 1000,
            "ageing_days": 0,
            "ageing_bucket": "LESS_THAN_OR_EQUAL_6_MONTHS",
            "source_channel": "EXCEL_CSV",
            "is_secured": False,
            "is_doubtful": False,
        }
    ]

    validate_engagement_state(payload)


def test_canonical_schema_accepts_nullable_stock_and_asset_source_values() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    payload["source_data"]["stock_summary"] = [
        {
            "item_name": "Imported stock",
            "stock_group": None,
            "unit": "",
            "opening_qty": None,
            "opening_value": None,
            "closing_qty": None,
            "closing_value": None,
        }
    ]
    payload["source_data"]["zoho_asset_references"] = [
        {
            "asset_name": "Imported asset",
            "asset_number": None,
            "purchase_price": None,
            "current_value": None,
            "purchase_date": None,
            "depreciation_type": None,
            "asset_account_id": None,
        }
    ]

    validate_engagement_state(payload)


def test_canonical_schema_accepts_all_emitted_classification_sources() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    base_mapping = dict(payload["classification"]["mappings"][0])
    payload["classification"]["mappings"] = [
        {
            **base_mapping,
            "ledger_id": f"ledger-{index}",
            "ledger_name": f"Ledger {index}",
            "icai_note": "UNCLASSIFIED" if source == "UNCLASSIFIED" else "NOTE_17_CASH_AND_BANK",
            "classification_source": source,
            "confirmed": source == "USER_MANUAL",
        }
        for index, source in enumerate(
            (
                "PRIOR_YEAR",
                "TALLY_GROUP",
                "ZOHO_ACCOUNT_TYPE",
                "KEYWORD",
                "USER_MANUAL",
                "UNCLASSIFIED",
            ),
            start=1,
        )
    ]

    validate_engagement_state(payload)


def test_canonical_schema_rejects_mapping_without_classification_source() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    del payload["classification"]["mappings"][0]["classification_source"]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("validations", "hard_blockers"),
        ("validations", "warnings"),
        ("validations", "import_issues"),
        ("validations", "checks"),
        ("source_data", "import_log"),
        ("source_data", "trial_balance"),
        ("source_data", "trade_payables_billwise"),
        ("source_data", "trade_receivables_billwise"),
        ("applicability", "note_30"),
        ("notes", "note_30"),
        ("export", "ready_for_draft"),
        ("export", "ready_for_final"),
        ("export", "final_blockers"),
        ("export", "exports"),
    ],
)
def test_validate_engagement_state_rejects_missing_live_workflow_fields(
    section: str,
    field: str,
) -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    del payload[section][field]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_rejects_stale_applicability_note_keys() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    del payload["applicability"]["note_3"]
    payload["applicability"]["note_3a"] = True
    del payload["applicability"]["note_5"]
    payload["applicability"]["note_5_lt"] = True
    payload["applicability"]["note_27_contingent"] = True

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_rejects_extra_legacy_applicability_note_keys() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    payload["applicability"]["note_3a"] = True

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_rejects_malformed_prepared_note_envelope() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    del payload["notes"]["note_3"]["title"]

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)


def test_canonical_schema_rejects_extra_legacy_top_level_note_keys() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    payload = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    payload["notes"]["note_3a"] = {}

    with pytest.raises(ValidationError):
        validate_engagement_state(payload)
