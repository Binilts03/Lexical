from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from decimal import Decimal

from lxml import etree

from app.core.config import get_settings
from app.domain.imports.common import (
    hard_block,
    make_bill_outstanding,
    merge_duplicate_ledgers,
    parse_amount,
    parse_source_date,
    validate_trial_balance_total,
)
from app.domain.imports.models import (
    BillOutstanding,
    ImportIssue,
    ImportResult,
    NormalizedLedger,
    Severity,
    SourceChannel,
    StockSummaryRow,
)

NCE_XML_SUPPORTED_CONSTITUTIONS = {
    "PROPRIETORSHIP",
    "HUF",
    "PARTNERSHIP_REGISTERED",
    "PARTNERSHIP_UNREGISTERED",
}

TALLY_TRIAL_BALANCE_GROUP_NAMES = {
    "BANK ACCOUNTS",
    "BRANCH / DIVISIONS",
    "CAPITAL ACCOUNT",
    "CASH-IN-HAND",
    "CURRENT ASSETS",
    "CURRENT LIABILITIES",
    "DEPOSITS (ASSET)",
    "DIRECT EXPENSES",
    "DIRECT EXPENSE",
    "DIRECT INCOME",
    "DIRECT INCOMES",
    "DUTIES & TAXES",
    "FIXED ASSETS",
    "INDIRECT EXPENSES",
    "INDIRECT EXPENSE",
    "INDIRECT INCOMES",
    "INDIRECT INCOME",
    "INVESTMENTS",
    "LOANS & ADVANCES (ASSET)",
    "LOANS (LIABILITY)",
    "PURCHASE ACCOUNTS",
    "PURCHASE ACCOUNT",
    "SALES ACCOUNTS",
    "SALES ACCOUNT",
    "STOCK-IN-HAND",
    "SUNDRY CREDITORS",
    "SUNDRY DEBTORS",
    "SUSPENSE A/C",
}


def parse_tally_import(
    *,
    engagement_period_end: date,
    entity_constitution: str,
    ledger_master_xml: bytes | None = None,
    bills_receivable_xml: bytes | None = None,
    bills_payable_xml: bytes | None = None,
    stock_summary_xml: bytes | None = None,
    nce_xml: bytes | None = None,
    trial_balance_xml: bytes | None = None,
) -> ImportResult:
    issues: list[ImportIssue] = []
    ledgers: list[NormalizedLedger]
    receivables_source = bills_receivable_xml
    payables_source = bills_payable_xml
    stock_source = stock_summary_xml
    source_channel = SourceChannel.TALLY_XML

    if nce_xml is not None:
        source_channel = SourceChannel.TALLY_NCE_XML
        ledgers = _parse_ledgers(
            nce_xml,
            opening_required=False,
            source_channel=source_channel,
        )
        receivables_source = receivables_source or nce_xml
        payables_source = payables_source or nce_xml
        stock_source = stock_source or nce_xml
        if entity_constitution not in NCE_XML_SUPPORTED_CONSTITUTIONS:
            issues.append(
                ImportIssue(
                    code="TALLY_NCE_XML_ENTITY_UNSUPPORTED",
                    severity=Severity.WARNING,
                    message=(
                        "Tally NCE add-on XML supports only proprietorships, HUFs, "
                        "and partnership firms. Use the multi-file Tally XML package "
                        "for this entity type."
                    ),
                )
            )
    elif trial_balance_xml is not None:
        ledgers = _parse_ledgers(
            trial_balance_xml,
            opening_required=False,
            allow_empty=True,
            source_channel=source_channel,
        )
        if not ledgers:
            ledgers = _parse_trial_balance_report(trial_balance_xml)
        master_ledgers: list[NormalizedLedger] = []
        if ledger_master_xml is not None:
            master_ledgers = _parse_ledgers(
                ledger_master_xml,
                opening_required=False,
                allow_empty=True,
                source_channel=source_channel,
            )
            if not master_ledgers:
                master_ledgers = _parse_trial_balance_report(ledger_master_xml)
        master_by_name = {
            _normalized_ledger_name(ledger.ledger_name): ledger for ledger in master_ledgers
        }
        # The trial balance is the balance authority; the ledger master only
        # enriches matching rows with parent groups and opening balances.
        ledgers = [
            _merge_trial_balance_ledger(
                ledger, master_by_name.get(_normalized_ledger_name(ledger.ledger_name))
            )
            for ledger in ledgers
        ]
        if not master_ledgers:
            issues.append(_trial_balance_opening_balance_issue())
    elif ledger_master_xml is not None:
        ledgers = _parse_ledgers(
            ledger_master_xml,
            opening_required=False,
            allow_empty=True,
            source_channel=source_channel,
        )
        if not ledgers:
            ledgers = _parse_trial_balance_report(ledger_master_xml)
            issues.append(_trial_balance_opening_balance_issue())
    else:
        hard_block(
            "TALLY_LEDGER_MASTER_REQUIRED",
            "Upload a Tally ledger master XML, optional NCE XML, or trial balance XML fallback.",
        )

    merged_ledgers, duplicate_issues = merge_duplicate_ledgers(ledgers)
    validate_trial_balance_total(merged_ledgers)
    issues.extend(duplicate_issues)

    trade_receivables = _parse_bills(
        receivables_source,
        engagement_period_end,
        source_channel=source_channel,
        debit_nature=True,
        issues=issues,
    )
    trade_payables = _parse_bills(
        payables_source,
        engagement_period_end,
        source_channel=source_channel,
        debit_nature=False,
        issues=issues,
    )
    return ImportResult(
        source_channel=source_channel,
        ledgers=merged_ledgers,
        issues=issues,
        trade_receivables=trade_receivables,
        trade_payables=trade_payables,
        stock_summary=_parse_stock_summary(stock_source),
    )


def _parse_ledgers(
    file_bytes: bytes,
    *,
    opening_required: bool,
    source_channel: SourceChannel,
    allow_empty: bool = False,
) -> list[NormalizedLedger]:
    root = _parse_xml(file_bytes)
    ledgers: list[NormalizedLedger] = []
    for element in _elements_named(root, {"LEDGER", "ACCOUNT"}):
        name = _ledger_name(element)
        if not name:
            continue
        closing = _first_amount(element, ("CLOSINGBALANCE", "TNETBALANCE", "BALANCE"))
        if closing is None:
            continue
        opening = _first_amount(element, ("OPENINGBALANCE",))
        if opening_required and opening is None:
            continue
        ledgers.append(
            NormalizedLedger(
                ledger_name=name.strip(),
                source_parent_group=_text(element, "PARENT"),
                source_account_type=None,
                opening_balance=opening,
                closing_balance=closing,
                source_channel=source_channel,
            )
        )
    if not ledgers and not allow_empty:
        hard_block("ZERO_ROW_IMPORT", "Tally XML contains no ledger rows.")
    return ledgers


def _parse_trial_balance_report(file_bytes: bytes) -> list[NormalizedLedger]:
    root = _parse_xml(file_bytes)
    rows: list[tuple[str, float | None, float | None]] = []
    pending_name: str | None = None

    for element in root.iter():
        local_name = _local_name(element)
        if local_name == "DSPACCNAME":
            pending_name = _descendant_text(element, "DSPDISPNAME")
            continue
        if local_name != "DSPACCINFO" or pending_name is None:
            continue

        debit = parse_amount(_trial_balance_amount(element, "DSPCLDRAMTA"))
        credit = parse_amount(_trial_balance_amount(element, "DSPCLCRAMTA"))
        if debit is None and credit is None:
            pending_name = None
            continue
        rows.append((pending_name.strip(), debit, credit))
        pending_name = None

    if not rows:
        hard_block("ZERO_ROW_IMPORT", "Tally XML contains no ledger rows.")
    return _best_trial_balance_candidate(rows)


def _trial_balance_amount(element: etree._Element, outer_name: str) -> str | None:
    """Read a trial-balance closing amount from a DSP* wrapper element.

    TallyPrime nests the value one level deeper than the wrapper, e.g.
    ``<DSPCLDRAMTA><DSPCLDRAMT>1000.00</DSPCLDRAMT></DSPCLDRAMTA>``, while
    some exports invert the nesting. Accept both shapes.
    """
    for descendant in element.iter():
        if descendant is element:
            continue
        if _local_name(descendant) != outer_name:
            continue
        text = descendant.text.strip() if descendant.text else ""
        if text:
            return text
        for child in descendant.iter():
            if child is descendant:
                continue
            child_text = child.text.strip() if child.text else ""
            if child_text:
                return child_text
        return None
    return None


def _best_trial_balance_candidate(
    rows: list[tuple[str, float | None, float | None]],
) -> list[NormalizedLedger]:
    candidates = [
        _prune_trial_balance_subtotals(
            [
                _trial_balance_ledger(name, abs(credit or 0.0) - abs(debit or 0.0))
                for name, debit, credit in rows
            ]
        ),
        _prune_trial_balance_subtotals(
            [
                _trial_balance_ledger(name, (debit or 0.0) + (credit or 0.0))
                for name, debit, credit in rows
            ]
        ),
    ]
    return min(candidates, key=_trial_balance_abs_difference)


def _trial_balance_ledger(name: str, closing_balance: float) -> NormalizedLedger:
    return NormalizedLedger(
        ledger_name=name,
        source_parent_group=None,
        source_account_type=None,
        opening_balance=None,
        closing_balance=closing_balance,
        source_channel=SourceChannel.TALLY_XML,
    )


def _trial_balance_abs_difference(ledgers: list[NormalizedLedger]) -> Decimal:
    return abs(
        sum(
            (Decimal(str(ledger.closing_balance)) for ledger in ledgers),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
    )


def _prune_trial_balance_subtotals(ledgers: list[NormalizedLedger]) -> list[NormalizedLedger]:
    result = list(ledgers)
    changed = True
    while changed:
        changed = False
        for index in range(len(result) - 2, -1, -1):
            ledger_name = result[index].ledger_name
            # "PROFIT & LOSS A/C" is a real ledger row in a Tally trial
            # balance; it must never be pruned, even when its balance
            # coincidentally matches the sum of the rows that follow it.
            if _is_protected_trial_balance_row(ledger_name):
                continue
            is_known_group = ledger_name.upper() in TALLY_TRIAL_BALANCE_GROUP_NAMES
            total = Decimal("0.00")
            for child_index in range(index + 1, len(result)):
                total += Decimal(str(result[child_index].closing_balance))
                subtotal = Decimal(str(result[index].closing_balance))
                if abs((total - subtotal).quantize(Decimal("0.01"))) > Decimal("0.01"):
                    continue
                # A row whose balance equals the sum of the contiguous block
                # that follows it is a Tally group subtotal row (Tally prints
                # expanded groups immediately above their children). Custom
                # groups (e.g. "Partners Current A/c") are not in the known
                # set, so they are only pruned when the block has at least two
                # rows: a single-row match is indistinguishable from duplicate
                # ledger balances such as equal partner capital accounts.
                if not is_known_group and child_index - index < 2:
                    continue
                parent_group = ledger_name
                for child_position in range(index + 1, child_index + 1):
                    if result[child_position].source_parent_group is None:
                        result[child_position] = replace(
                            result[child_position],
                            source_parent_group=parent_group,
                        )
                del result[index]
                changed = True
                break
            if changed:
                break
    return result


def _is_protected_trial_balance_row(ledger_name: str) -> bool:
    upper = ledger_name.upper()
    return "PROFIT" in upper and "LOSS" in upper


def _normalized_ledger_name(name: str) -> str:
    return " ".join(name.lower().split())


def _merge_trial_balance_ledger(
    ledger: NormalizedLedger,
    master: NormalizedLedger | None,
) -> NormalizedLedger:
    """Combine a trial-balance row with its ledger-master counterpart.

    The trial balance owns the closing balance; the master supplies the
    parent group, account type, and opening balance when the trial balance
    row does not carry them.
    """
    if master is None:
        return replace(ledger, opening_balance=None)
    return replace(
        ledger,
        source_parent_group=ledger.source_parent_group or master.source_parent_group,
        source_account_type=ledger.source_account_type or master.source_account_type,
        opening_balance=master.opening_balance,
    )


def _trial_balance_opening_balance_issue() -> ImportIssue:
    return ImportIssue(
        code="TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED",
        severity=Severity.INFO,
        message=(
            "Trial Balance XML fallback does not contain year-start opening "
            "balances. Capital, reserve, and partner account openings must "
            "be entered or rolled forward manually."
        ),
    )


def _parse_bills(
    file_bytes: bytes | None,
    period_end: date,
    *,
    source_channel: SourceChannel,
    debit_nature: bool,
    issues: list[ImportIssue],
) -> list[BillOutstanding]:
    if file_bytes is None:
        return []
    root = _parse_xml(file_bytes)
    bills: list[BillOutstanding] = []
    msme_flagged_parties: list[str] = []
    for element in _candidate_bill_elements(root):
        party_name = (
            _text(element, "LEDGERNAME")
            or _text(element, "PARTYNAME")
            or _ancestor_text(element, "LEDGERNAME")
            or _ancestor_text(element, "PARTYLEDGERNAME")
        )
        amount = _bill_outstanding_amount(
            element,
            ("PENDINGAMOUNT", "OUTSTANDINGAMOUNT", "BALANCE", "AMOUNT"),
            debit_nature=debit_nature,
        )
        if not party_name or amount is None:
            continue
        bill_date = (
            _text(element, "BILLDATE") or _text(element, "DATE") or _ancestor_text(element, "DATE")
        )
        is_msme = _msme_flag(element)
        if is_msme:
            msme_flagged_parties.append(party_name)
        bills.append(
            make_bill_outstanding(
                party_name=party_name,
                bill_number=(
                    _text(element, "BILLNO")
                    or _text(element, "BILLNUMBER")
                    or _text(element, "NAME")
                ),
                bill_date=parse_source_date(bill_date),
                due_date=parse_source_date(
                    _text(element, "DUEDATE") or _text(element, "BILLCREDITPERIOD")
                ),
                outstanding_amount=amount,
                source_channel=source_channel,
                period_end=period_end,
                is_msme=is_msme,
            )
        )
    if msme_flagged_parties:
        issues.append(_msme_suggestion_issue(msme_flagged_parties, debit_nature=debit_nature))
    return bills


def _msme_suggestion_issue(party_names: list[str], *, debit_nature: bool) -> ImportIssue:
    direction = "receivable" if debit_nature else "payable"
    parties = ", ".join(sorted(set(party_names)))
    return ImportIssue(
        code="TALLY_BILLS_MSME_FLAG_SUGGESTION",
        severity=Severity.INFO,
        message=(
            f"The {direction} bills file flags these parties as MSME-registered: {parties}. "
            "Treat this as a suggestion only; confirm the MSME split manually in Note 9 "
            "before relying on MSME disclosures."
        ),
    )


def _bill_outstanding_amount(
    element: etree._Element,
    child_names: tuple[str, ...],
    *,
    debit_nature: bool,
) -> float | None:
    """Return a signed bill outstanding.

    Tally marks normal receivable balances "Dr" and normal payable balances
    "Cr"; the opposite marker (or an explicit negative value) indicates a
    credit/debit note that reduces the party's outstanding, so the sign must
    be preserved rather than forced positive.
    """
    for child_name in child_names:
        text = _text(element, child_name)
        amount = parse_amount(text)
        if amount is None:
            continue
        if text is not None and re.search(r"\b(dr|cr)\b", text.lower()):
            return -amount if debit_nature else amount
        return amount
    return None


def _parse_stock_summary(file_bytes: bytes | None) -> list[StockSummaryRow]:
    if file_bytes is None:
        return []
    root = _parse_xml(file_bytes)
    stock_rows: list[StockSummaryRow] = []
    for element in _elements_named(root, {"STOCKITEM", "STOCK"}):
        item_name = _text(element, "STOCKITEMNAME") or _text(element, "NAME")
        if not item_name:
            continue
        stock_rows.append(
            StockSummaryRow(
                item_name=item_name,
                stock_group=_text(element, "PARENT"),
                opening_qty=_first_amount(element, ("OPENINGQTY", "OPENINGQUANTITY")),
                opening_value=_first_amount(element, ("OPENINGVALUE",)),
                closing_qty=_first_amount(element, ("CLOSINGQTY", "CLOSINGQUANTITY")),
                closing_value=_first_amount(element, ("CLOSINGVALUE",)),
            )
        )
    return stock_rows


def _candidate_bill_elements(root: etree._Element) -> Iterable[etree._Element]:
    for element in root.iter():
        if _local_name(element) in {
            "BILL",
            "BILLOUTSTANDING",
            "BILLALLOCATIONS.LIST",
            "OUTSTANDING",
        }:
            yield element


def _decode_xml_bytes(content: bytes) -> bytes:
    """Normalize XML bytes to UTF-8, handling UTF-16LE/BE and UTF-8 BOM variants.

    Tally Prime exports are frequently saved as UTF-16LE with a BOM (0xFF 0xFE).
    lxml rejects these unless they carry an explicit XML declaration with the
    matching encoding attribute.  Re-encoding to UTF-8 before parsing is the
    safest path because lxml handles UTF-8 natively without a declaration.
    """
    # UTF-16 LE BOM: FF FE
    if content[:2] == b"\xff\xfe":
        return content.decode("utf-16-le").encode("utf-8")
    # UTF-16 BE BOM: FE FF
    if content[:2] == b"\xfe\xff":
        return content.decode("utf-16-be").encode("utf-8")
    # UTF-8 BOM: EF BB BF — strip it so lxml does not choke
    if content[:3] == b"\xef\xbb\xbf":
        return content[3:]
    return content


def _parse_xml(file_bytes: bytes) -> etree._Element:
    file_bytes = _decode_xml_bytes(file_bytes)
    upper_bytes = file_bytes[:2048].upper()
    if b"<!DOCTYPE" in upper_bytes or b"<!ENTITY" in upper_bytes:
        hard_block(
            "TALLY_XML_ENTITY_DECLARATION_REJECTED",
            "Tally XML containing DTD or entity declarations is not accepted.",
        )
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        recover=False,
        huge_tree=False,
    )
    try:
        root = etree.fromstring(file_bytes, parser=parser)
    except etree.XMLSyntaxError as exc:
        hard_block("MALFORMED_TALLY_XML", "Uploaded Tally XML is malformed and was rejected.")
        raise AssertionError("unreachable") from exc
    _block_oversized_xml(root)
    _block_failed_tally_response(root)
    return root


def _block_oversized_xml(root: etree._Element) -> None:
    max_nodes = get_settings().max_xml_nodes
    node_count = 0
    for _element in root.iter():
        node_count += 1
        if node_count > max_nodes:
            hard_block(
                "TALLY_XML_NODE_LIMIT_EXCEEDED",
                f"Tally XML exceeds the configured {max_nodes} node limit.",
            )


def _block_failed_tally_response(root: etree._Element) -> None:
    status = _descendant_text(root, "STATUS")
    if status not in {"0", "-1"}:
        return
    code = _descendant_text(root, "CODE")
    description = (
        _descendant_text(root, "DESC") or "TallyPrime reported that the XML request failed."
    )
    suffix = f" Code: {code}." if code else ""
    hard_block(
        "TALLY_XML_RESPONSE_FAILED",
        f"TallyPrime XML response failed. {description}.{suffix}",
    )


def _elements_named(root: etree._Element, names: set[str]) -> Iterable[etree._Element]:
    for element in root.iter():
        if _local_name(element) in names:
            yield element


def _text(element: etree._Element, child_name: str) -> str | None:
    for child in element:
        if _local_name(child) == child_name:
            text = child.text.strip() if child.text else ""
            return text or None
    return None


def _descendant_text(element: etree._Element, descendant_name: str) -> str | None:
    for descendant in element.iter():
        if descendant is element:
            continue
        if _local_name(descendant) == descendant_name:
            text = descendant.text.strip() if descendant.text else ""
            return text or None
    return None


def _ancestor_text(element: etree._Element, child_name: str) -> str | None:
    parent = element.getparent()
    while parent is not None:
        text = _text(parent, child_name)
        if text:
            return text
        parent = parent.getparent()
    return None


def _msme_flag(element: etree._Element) -> bool:
    for tag_name in (
        "ISMSME",
        "ISMSMEREGISTERED",
        "MSMEREGISTERED",
        "MSMEREGISTRATION",
        "MSMEREGISTRATIONNUMBER",
        "UDYAMREGISTRATIONNUMBER",
    ):
        value = _text(element, tag_name) or _ancestor_text(element, tag_name)
        if _truthy_tally_value(value):
            return True
    return False


def _truthy_tally_value(value: str | None) -> bool:
    if value is None:
        return False
    normalized = value.strip().lower()
    if not normalized or normalized in {"no", "false", "0", "not applicable", "na", "n/a"}:
        return False
    return True


def _ledger_name(element: etree._Element) -> str | None:
    direct_name = (
        _text(element, "NAME")
        or _attribute_text(element, "NAME")
        or _attribute_text(element, "name")
    )
    if direct_name:
        return direct_name
    for descendant in element.iter():
        if descendant is element:
            continue
        if _local_name(descendant) == "NAME" and descendant.text:
            text = str(descendant.text).strip()
            if text:
                return text
    return None


def _attribute_text(element: etree._Element, name: str) -> str | None:
    value = element.get(name)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _first_amount(element: etree._Element, child_names: tuple[str, ...]) -> float | None:
    for child_name in child_names:
        amount = parse_amount(_text(element, child_name))
        if amount is not None:
            return amount
    return None


def _local_name(element: etree._Element) -> str:
    if not isinstance(element.tag, str):
        return ""
    return str(etree.QName(element).localname).upper()
