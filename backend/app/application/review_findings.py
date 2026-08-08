from __future__ import annotations

from decimal import Decimal, InvalidOperation


def build_review_findings(canonical_state: dict, classifications: list[object]) -> list[dict]:
    findings: list[dict] = []
    notes = canonical_state.get("notes", {}) if isinstance(canonical_state, dict) else {}
    statements = canonical_state.get("statements", {}) if isinstance(canonical_state, dict) else {}

    findings.extend(_disclosure_findings(notes))
    findings.extend(_classification_pattern_findings(classifications))
    findings.extend(_analytical_findings(statements))
    findings.extend(_capital_findings(notes, statements))
    return findings


def _disclosure_findings(notes: dict) -> list[dict]:
    findings: list[dict] = []
    note_5 = notes.get("note_5", {}) if isinstance(notes, dict) else {}
    for borrowing in _rows(note_5, "borrowings"):
        if (
            str(borrowing.get("security_status", "")).lower() == "secured"
            and _amount(borrowing.get("amount_cy")) != 0
            and not str(borrowing.get("security_terms") or "").strip()
        ):
            findings.append(
                _finding(
                    "SECURED_LOAN_SECURITY_DISCLOSURE_MISSING",
                    "DISCLOSURE_COMPLETENESS",
                    "WARNING",
                    (
                        "Security disclosure is missing for secured borrowing "
                        f"{borrowing.get('lender_name', '')}."
                    ),
                    "Capture security terms in Note 5 before finalising.",
                    "note_5",
                )
            )
    note_15 = notes.get("note_15", {}) if isinstance(notes, dict) else {}
    inventory_total = _amount(note_15.get("total_cy")) or _amount(
        (note_15.get("inventory_breakup") or {}).get("total_cy")
    )
    breakup = (note_15.get("inventory_breakup") or {}) if isinstance(note_15, dict) else {}
    categories = breakup.get("categories", {}) if isinstance(breakup, dict) else {}
    has_breakup = any(
        _amount(category.get("current_year")) != 0 or _amount(category.get("previous_year")) != 0
        for category in categories.values()
        if isinstance(category, dict)
    ) or bool(breakup.get("items"))
    if inventory_total != 0 and not has_breakup:
        findings.append(
            _finding(
                "INVENTORY_BREAKUP_MISSING",
                "DISCLOSURE_COMPLETENESS",
                "WARNING",
                "Inventory is present but inventory breakup is not populated.",
                "Provide inventory breakup in Note 15 or confirm why it is not applicable.",
                "note_15",
            )
        )
    return findings


def _classification_pattern_findings(classifications: list[object]) -> list[dict]:
    findings: list[dict] = []
    for row in classifications:
        note = str(getattr(row, "icai_note", ""))
        name = str(getattr(row, "ledger_name", ""))
        amount = _amount(getattr(row, "closing_balance", 0))
        if note == "NOTE_17_CASH_AND_BANK" and amount > 0:
            findings.append(
                _finding(
                    "BANK_NEGATIVE_BALANCE_REVIEW",
                    "ERROR_PATTERN",
                    "WARNING",
                    f"{name} has a credit/overdrawn bank balance.",
                    (
                        "Review classification and disclosure; if it is an overdraft, "
                        "classify through borrowings."
                    ),
                    "classification",
                )
            )
        if "draw" in name.lower() and "LOANS_AND_ADVANCES" in note:
            findings.append(
                _finding(
                    "DRAWINGS_CLASSIFIED_AS_ADVANCE_REVIEW",
                    "ERROR_PATTERN",
                    "WARNING",
                    f"{name} may represent owner/partner drawings.",
                    "Review classification with the preparer; do not auto-reclassify.",
                    "classification",
                )
            )
    return findings


def _analytical_findings(statements: dict) -> list[dict]:
    findings: list[dict] = []
    profit_loss = statements.get("profit_and_loss", {}) if isinstance(statements, dict) else {}
    cash_flow = statements.get("cash_flow") if isinstance(statements, dict) else {}
    if not isinstance(cash_flow, dict):
        cash_flow = {}
    findings.extend(
        _movement_finding(
            code="NET_PROFIT_MOVEMENT",
            current=profit_loss.get("profit_loss_for_year_cy"),
            previous=profit_loss.get("profit_loss_for_year_py"),
            label="Net profit",
            source="profit_and_loss",
        )
    )
    findings.extend(
        _movement_finding(
            code="CASH_FLOW_MOVEMENT",
            current=cash_flow.get("net_change_in_cash"),
            previous=cash_flow.get("net_change_in_cash_py"),
            label="Net cash flow",
            source="cash_flow",
        )
    )
    return findings


def _capital_findings(notes: dict, statements: dict) -> list[dict]:
    note_3 = notes.get("note_3", {}) if isinstance(notes, dict) else {}
    profit_loss = statements.get("profit_and_loss", {}) if isinstance(statements, dict) else {}
    profit = abs(_amount(profit_loss.get("profit_loss_for_year_cy")))
    drawings = sum(
        abs(_amount(partner.get("drawings") or partner.get("drawings_cy")))
        for partner in _rows(note_3.get("note_3a", {}), "partners")
    )
    if drawings > profit and drawings != 0:
        return [
            _finding(
                "CAPITAL_EROSION_REVIEW",
                "ANALYTICAL_REVIEW",
                "WARNING",
                f"Partner/proprietor drawings of {drawings:.2f} exceed profit of {profit:.2f}.",
                (
                    "Ask the preparer to explain capital erosion or confirm the capital "
                    "movement schedule."
                ),
                "note_3",
            )
        ]
    return []


def _movement_finding(
    *,
    code: str,
    current: object,
    previous: object,
    label: str,
    source: str,
) -> list[dict]:
    current_amount = _amount(current)
    previous_amount = _amount(previous)
    if previous_amount == 0:
        return []
    delta = current_amount - previous_amount
    if abs(delta) < max(abs(previous_amount) * Decimal("0.10"), Decimal("1.00")):
        return []
    percent = (delta / abs(previous_amount)) * Decimal("100")
    return [
        _finding(
            code,
            "ANALYTICAL_REVIEW",
            "INFO",
            f"{label} changed by {delta:.2f} ({percent:.1f}%).",
            "Document the reason for this movement in review notes if material.",
            source,
        )
    ]


def _rows(source: object, key: str) -> list[dict]:
    if not isinstance(source, dict):
        return []
    rows = source.get(key, [])
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _amount(value: object) -> Decimal:
    if value in (None, ""):
        return Decimal("0.00")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def _finding(
    code: str,
    category: str,
    severity: str,
    message: str,
    action: str,
    source: str,
) -> dict:
    return {
        "code": code,
        "category": category,
        "severity": severity,
        "message": message,
        "action": action,
        "source": source,
    }
