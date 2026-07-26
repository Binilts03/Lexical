from datetime import date

import pytest

from app.domain.imports.models import ImportHardBlock, SourceChannel
from app.domain.imports.tally_xml import (
    _prune_trial_balance_subtotals,
    _trial_balance_ledger,
    parse_tally_import,
)


def test_tally_xml_parser_blocks_official_failure_response() -> None:
    failed_response = b"""
    <ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <STATUS>0</STATUS>
      </HEADER>
      <BODY>
        <DATA>
          <STATUS.LIST>
            <STATUS>
              <CODE>123</CODE>
              <DESC>Invalid Request</DESC>
            </STATUS>
          </STATUS.LIST>
        </DATA>
      </BODY>
    </ENVELOPE>
    """

    with pytest.raises(ImportHardBlock) as exc:
        parse_tally_import(
            engagement_period_end=date(2026, 3, 31),
            entity_constitution="PROPRIETORSHIP",
            trial_balance_xml=failed_response,
        )

    assert exc.value.issue.code == "TALLY_XML_RESPONSE_FAILED"
    assert "Invalid Request" in exc.value.issue.message


def test_tally_xml_parser_accepts_official_enveloped_trial_balance_report() -> None:
    trial_balance_response = b"""
    <ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <STATUS>1</STATUS>
      </HEADER>
      <BODY>
        <DATA>
          <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT>100000.00</DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
          <DSPACCNAME><DSPDISPNAME>Cash-in-Hand</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT>100000.00</DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
        </DATA>
      </BODY>
    </ENVELOPE>
    """

    result = parse_tally_import(
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
        trial_balance_xml=trial_balance_response,
    )

    assert result.source_channel == SourceChannel.TALLY_XML
    assert [(row.ledger_name, row.closing_balance) for row in result.ledgers] == [
        ("Capital Account", 100000.0),
        ("Cash-in-Hand", -100000.0),
    ]


def test_tally_xml_parser_infers_parent_groups_from_trial_balance_subtotals() -> None:
    trial_balance_response = b"""
    <ENVELOPE>
      <DSPACCNAME><DSPDISPNAME>Fixed Assets</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMTA><DSPCLDRAMT>300.00</DSPCLDRAMT></DSPCLDRAMTA>
        <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Computer</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMTA><DSPCLDRAMT>100.00</DSPCLDRAMT></DSPCLDRAMTA>
        <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Furniture</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMTA><DSPCLDRAMT>200.00</DSPCLDRAMT></DSPCLDRAMTA>
        <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
        <DSPCLCRAMTA><DSPCLCRAMT>300.00</DSPCLCRAMT></DSPCLCRAMTA>
      </DSPACCINFO>
    </ENVELOPE>
    """

    result = parse_tally_import(
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
        trial_balance_xml=trial_balance_response,
    )

    assert [
        (row.ledger_name, row.source_parent_group, row.closing_balance) for row in result.ledgers
    ] == [
        ("Computer", "Fixed Assets", -100.0),
        ("Furniture", "Fixed Assets", -200.0),
        ("Capital Account", None, 300.0),
    ]


def test_prune_subtotals_never_removes_profit_and_loss_account() -> None:
    ledgers = [
        _trial_balance_ledger("Profit & Loss A/c", 300.0),
        _trial_balance_ledger("Ledger A", 100.0),
        _trial_balance_ledger("Ledger B", 200.0),
    ]

    result = _prune_trial_balance_subtotals(ledgers)

    assert [row.ledger_name for row in result] == [
        "Profit & Loss A/c",
        "Ledger A",
        "Ledger B",
    ]


def test_prune_subtotals_keeps_unknown_name_with_single_row_match() -> None:
    # A single-row match is indistinguishable from duplicate ledger balances
    # (e.g. two partner capital accounts with equal balances), so unknown
    # names are only pruned when they match a block of two or more rows.
    ledgers = [
        _trial_balance_ledger("Partner Current Account", 300.0),
        _trial_balance_ledger("Ledger A", 300.0),
        _trial_balance_ledger("Ledger B", 200.0),
    ]

    result = _prune_trial_balance_subtotals(ledgers)

    assert [row.ledger_name for row in result] == [
        "Partner Current Account",
        "Ledger A",
        "Ledger B",
    ]
    assert all(row.source_parent_group is None for row in result)


def test_prune_subtotals_removes_custom_group_with_multi_row_match() -> None:
    # Custom Tally groups (e.g. "Partners Current A/c" under Capital Account)
    # are not in the known-group set but are still printed as subtotal rows
    # above their children; a match against two or more following rows is a
    # group signature, not a coincidence.
    ledgers = [
        _trial_balance_ledger("Partners Current A/c", 300.0),
        _trial_balance_ledger("Partner A (Current) A/c", 100.0),
        _trial_balance_ledger("Partner B (Current) A/c", 200.0),
        _trial_balance_ledger("Profit & Loss A/c", 50.0),
    ]

    result = _prune_trial_balance_subtotals(ledgers)

    assert [(row.ledger_name, row.source_parent_group) for row in result] == [
        ("Partner A (Current) A/c", "Partners Current A/c"),
        ("Partner B (Current) A/c", "Partners Current A/c"),
        ("Profit & Loss A/c", None),
    ]


def test_prune_subtotals_still_removes_known_tally_group_subtotals() -> None:
    ledgers = [
        _trial_balance_ledger("Sundry Debtors", 300.0),
        _trial_balance_ledger("Customer A", 100.0),
        _trial_balance_ledger("Customer B", 200.0),
    ]

    result = _prune_trial_balance_subtotals(ledgers)

    assert [(row.ledger_name, row.source_parent_group) for row in result] == [
        ("Customer A", "Sundry Debtors"),
        ("Customer B", "Sundry Debtors"),
    ]


def test_tally_bill_outstanding_preserves_credit_note_sign() -> None:
    bills_xml = b"""
    <ENVELOPE>
      <BILL>
        <LEDGERNAME>Alpha Customer</LEDGERNAME>
        <BILLNO>INV-1</BILLNO>
        <BILLDATE>2025-10-01</BILLDATE>
        <PENDINGAMOUNT>1500.00 Dr</PENDINGAMOUNT>
      </BILL>
      <BILL>
        <LEDGERNAME>Alpha Customer</LEDGERNAME>
        <BILLNO>CN-1</BILLNO>
        <BILLDATE>2025-10-02</BILLDATE>
        <PENDINGAMOUNT>500.00 Cr</PENDINGAMOUNT>
      </BILL>
    </ENVELOPE>
    """

    result = parse_tally_import(
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
        trial_balance_xml=b"""
        <ENVELOPE>
          <DSPACCNAME><DSPDISPNAME>Capital</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT>1000.00</DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
          <DSPACCNAME><DSPDISPNAME>Cash</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT>1000.00</DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
        </ENVELOPE>
        """,
        bills_receivable_xml=bills_xml,
    )

    assert [(bill.bill_number, bill.outstanding_amount) for bill in result.trade_receivables] == [
        ("INV-1", 1500.0),
        ("CN-1", -500.0),
    ]


def test_tally_payable_bill_outstanding_preserves_debit_note_sign() -> None:
    bills_xml = b"""
    <ENVELOPE>
      <BILL>
        <LEDGERNAME>Beta Supplier</LEDGERNAME>
        <BILLNO>S-1</BILLNO>
        <BILLDATE>2025-10-01</BILLDATE>
        <PENDINGAMOUNT>2500.00 Cr</PENDINGAMOUNT>
      </BILL>
      <BILL>
        <LEDGERNAME>Beta Supplier</LEDGERNAME>
        <BILLNO>DN-1</BILLNO>
        <BILLDATE>2025-10-02</BILLDATE>
        <PENDINGAMOUNT>300.00 Dr</PENDINGAMOUNT>
      </BILL>
    </ENVELOPE>
    """

    result = parse_tally_import(
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
        trial_balance_xml=b"""
        <ENVELOPE>
          <DSPACCNAME><DSPDISPNAME>Capital</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT>1000.00</DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
          <DSPACCNAME><DSPDISPNAME>Cash</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT>1000.00</DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
        </ENVELOPE>
        """,
        bills_payable_xml=bills_xml,
    )

    assert [(bill.bill_number, bill.outstanding_amount) for bill in result.trade_payables] == [
        ("S-1", 2500.0),
        ("DN-1", -300.0),
    ]


def test_tally_trial_balance_report_with_custom_groups_and_utf16_tallies() -> None:
    # Mirrors the real-world TallyPrime trial balance export shape:
    # UTF-16 (BOM, no declaration), negative debit amounts, known groups,
    # a custom group ("Partners Current A/c"), equal partner balances, and
    # a trailing "Profit & Loss A/c" ledger.
    rows = [
        ("Capital Account", None, "300.00"),
        ("Partner A (Capital) A/c", None, "100.00"),
        ("Partner B (Capital) A/c", None, "100.00"),
        ("Partner C (Capital) A/c", None, "100.00"),
        ("Partners Current A/c", None, "250.00"),
        ("Partner A (Current) A/c", None, "120.00"),
        ("Partner B (Current) A/c", None, "130.00"),
        ("Fixed Assets", "-675.00", None),
        ("Machinery", "-475.00", None),
        ("Vehicle", "-200.00", None),
        ("Duties & Taxes", None, "50.00"),
        ("Profit & Loss A/c", None, "75.00"),
    ]
    xml_rows = "".join(
        "<DSPACCNAME><DSPDISPNAME>{name}</DSPDISPNAME></DSPACCNAME>"
        "<DSPACCINFO>"
        "<DSPCLDRAMTA>{debit}</DSPCLDRAMTA>"
        "<DSPCLCRAMTA>{credit}</DSPCLCRAMTA>"
        "</DSPACCINFO>".format(
            name=name.replace("&", "&amp;"), debit=debit or "", credit=credit or ""
        )
        for name, debit, credit in rows
    )
    xml_bytes = f"<ENVELOPE>{xml_rows}</ENVELOPE>".encode("utf-16")

    result = parse_tally_import(
        engagement_period_end=date(2025, 3, 31),
        entity_constitution="PARTNERSHIP_REGISTERED",
        trial_balance_xml=xml_bytes,
    )

    assert [
        (row.ledger_name, row.source_parent_group, row.closing_balance) for row in result.ledgers
    ] == [
        ("Partner A (Capital) A/c", "Capital Account", 100.0),
        ("Partner B (Capital) A/c", "Capital Account", 100.0),
        ("Partner C (Capital) A/c", "Capital Account", 100.0),
        ("Partner A (Current) A/c", "Partners Current A/c", 120.0),
        ("Partner B (Current) A/c", "Partners Current A/c", 130.0),
        ("Machinery", "Fixed Assets", -475.0),
        ("Vehicle", "Fixed Assets", -200.0),
        ("Duties & Taxes", None, 50.0),
        ("Profit & Loss A/c", None, 75.0),
    ]
