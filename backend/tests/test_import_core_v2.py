from datetime import date
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.domain.imports.excel_csv import parse_excel_csv_import
from app.domain.imports.models import BalanceConvention, ImportHardBlock, SourceChannel
from app.domain.imports.tally_xml import parse_tally_import

LEDGER_MASTER_XML = b"""
<ENVELOPE>
  <BODY>
    <LEDGER>
      <NAME>Cash</NAME>
      <PARENT>Cash-in-Hand</PARENT>
      <OPENINGBALANCE>-500</OPENINGBALANCE>
      <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
    </LEDGER>
    <LEDGER>
      <NAME>Capital</NAME>
      <PARENT>Capital Account</PARENT>
      <OPENINGBALANCE>2000</OPENINGBALANCE>
      <TNETBALANCE>1000</TNETBALANCE>
    </LEDGER>
  </BODY>
</ENVELOPE>
"""


def test_tally_ledger_master_normalises_ledgers_to_signed_internal_format() -> None:
    result = parse_tally_import(
        ledger_master_xml=LEDGER_MASTER_XML,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="TRUST_REGISTERED",
    )

    assert result.source_channel == SourceChannel.TALLY_XML
    ledger_balances = [
        (row.ledger_name, row.opening_balance, row.closing_balance) for row in result.ledgers
    ]
    assert ledger_balances == [
        ("Cash", -500, -1000),
        ("Capital", 2000, 1000),
    ]
    assert result.preprocessing_notice_acknowledgement_required is True


def test_tally_xml_parser_ignores_comments_during_tree_walks() -> None:
    result = parse_tally_import(
        ledger_master_xml=b"""
        <ENVELOPE>
          <!-- Tally exports often include human-readable report headers. -->
          <BODY>
            <LEDGER>
              <NAME>Cash</NAME>
              <PARENT>Cash-in-Hand</PARENT>
              <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
            </LEDGER>
            <LEDGER>
              <NAME>Capital</NAME>
              <PARENT>Capital Account</PARENT>
              <CLOSINGBALANCE>1000</CLOSINGBALANCE>
            </LEDGER>
          </BODY>
        </ENVELOPE>
        """,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="TRUST_REGISTERED",
    )

    assert [ledger.ledger_name for ledger in result.ledgers] == ["Cash", "Capital"]


def test_tally_xml_rejects_malformed_payload_without_recovery() -> None:
    with pytest.raises(ImportHardBlock) as exc_info:
        parse_tally_import(
            ledger_master_xml=b"<ENVELOPE><LEDGER><NAME>Cash</NAME>",
            engagement_period_end=date(2026, 3, 31),
            entity_constitution="TRUST_REGISTERED",
        )

    assert exc_info.value.issue.code == "MALFORMED_TALLY_XML"


def test_tally_xml_rejects_dtd_or_entity_declarations() -> None:
    xml = b"""<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
    <ENVELOPE><LEDGER><NAME>&xxe;</NAME></LEDGER></ENVELOPE>"""

    with pytest.raises(ImportHardBlock) as exc_info:
        parse_tally_import(
            ledger_master_xml=xml,
            engagement_period_end=date(2026, 3, 31),
            entity_constitution="TRUST_REGISTERED",
        )

    assert exc_info.value.issue.code == "TALLY_XML_ENTITY_DECLARATION_REJECTED"


def test_excel_csv_rejects_legacy_spreadsheet_extensions_without_optional_deps() -> None:
    with pytest.raises(ImportHardBlock) as exc_info:
        parse_excel_csv_import("trial-balance.xls", b"legacy bytes")

    assert exc_info.value.issue.code == "UNRECOGNISED_FILE_FORMAT"


def test_tally_billwise_outstanding_uses_due_date_ageing_buckets() -> None:
    bills_xml = b"""
    <ENVELOPE>
      <BILL>
        <LEDGERNAME>Alpha Customer</LEDGERNAME>
        <BILLNO>A-1</BILLNO>
        <BILLDATE>2025-09-01</BILLDATE>
        <DUEDATE>2025-10-01</DUEDATE>
        <PENDINGAMOUNT>1500</PENDINGAMOUNT>
      </BILL>
      <BILL>
        <LEDGERNAME>Beta Customer</LEDGERNAME>
        <BILLNO>B-1</BILLNO>
        <BILLDATE>2025-01-01</BILLDATE>
        <PENDINGAMOUNT>2500</PENDINGAMOUNT>
      </BILL>
    </ENVELOPE>
    """

    result = parse_tally_import(
        ledger_master_xml=LEDGER_MASTER_XML,
        bills_receivable_xml=bills_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PARTNERSHIP_REGISTERED",
    )

    assert [bill.ageing_bucket for bill in result.trade_receivables] == [
        "LESS_THAN_OR_EQUAL_6_MONTHS",
        "MORE_THAN_6_MONTHS",
    ]
    assert result.trade_receivables[1].ageing_days == 455


def test_tally_bill_allocations_inherit_party_and_date_from_voucher_context() -> None:
    bills_xml = b"""
    <ENVELOPE>
      <TALLYMESSAGE>
        <VOUCHER>
          <DATE>20251101</DATE>
          <PARTYLEDGERNAME>Alpha Customer</PARTYLEDGERNAME>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>Alpha Customer</LEDGERNAME>
            <BILLALLOCATIONS.LIST>
              <NAME>INV-99</NAME>
              <BILLCREDITPERIOD>20251201</BILLCREDITPERIOD>
              <AMOUNT>1500.00 Dr</AMOUNT>
            </BILLALLOCATIONS.LIST>
          </ALLLEDGERENTRIES.LIST>
        </VOUCHER>
      </TALLYMESSAGE>
    </ENVELOPE>
    """

    result = parse_tally_import(
        ledger_master_xml=LEDGER_MASTER_XML,
        bills_receivable_xml=bills_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PARTNERSHIP_REGISTERED",
    )

    assert len(result.trade_receivables) == 1
    bill = result.trade_receivables[0]
    assert bill.party_name == "Alpha Customer"
    assert bill.bill_number == "INV-99"
    assert bill.bill_date == date(2025, 11, 1)
    assert bill.due_date == date(2025, 12, 1)
    assert bill.outstanding_amount == 1500


def test_tally_payable_bill_preserves_msme_source_marker() -> None:
    bills_xml = b"""
    <ENVELOPE>
      <BILL>
        <LEDGERNAME>MSME Supplier</LEDGERNAME>
        <BILLNO>S-1</BILLNO>
        <BILLDATE>2025-08-01</BILLDATE>
        <PENDINGAMOUNT>2500</PENDINGAMOUNT>
        <UDYAMREGISTRATIONNUMBER>UDYAM-KL-01-0000001</UDYAMREGISTRATIONNUMBER>
      </BILL>
    </ENVELOPE>
    """

    result = parse_tally_import(
        ledger_master_xml=LEDGER_MASTER_XML,
        bills_payable_xml=bills_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PARTNERSHIP_REGISTERED",
    )

    assert result.trade_payables[0].party_name == "MSME Supplier"
    assert result.trade_payables[0].is_msme is True
    suggestion_issues = [
        issue for issue in result.issues if issue.code == "TALLY_BILLS_MSME_FLAG_SUGGESTION"
    ]
    assert len(suggestion_issues) == 1
    assert "MSME Supplier" in suggestion_issues[0].message
    assert "suggestion only" in suggestion_issues[0].message


def test_tally_parser_accepts_nested_tally_name_lists_and_bill_allocations() -> None:
    tally_xml = b"""
    <ENVELOPE>
      <LEDGER>
        <LANGUAGENAME.LIST>
          <NAME.LIST TYPE="String">
            <NAME>Cash</NAME>
          </NAME.LIST>
        </LANGUAGENAME.LIST>
        <PARENT>Cash-in-Hand</PARENT>
        <CLOSINGBALANCE>1,000.00 Dr</CLOSINGBALANCE>
      </LEDGER>
      <LEDGER NAME="Capital">
        <PARENT>Capital Account</PARENT>
        <CLOSINGBALANCE>1,000.00 Cr</CLOSINGBALANCE>
      </LEDGER>
      <BILLALLOCATIONS.LIST>
        <LEDGERNAME>Alpha Customer</LEDGERNAME>
        <BILLTYPE>New Ref</BILLTYPE>
        <NAME>A-1</NAME>
        <BILLDATE>2025-10-01</BILLDATE>
        <AMOUNT>250.00 Dr</AMOUNT>
      </BILLALLOCATIONS.LIST>
    </ENVELOPE>
    """

    result = parse_tally_import(
        nce_xml=tally_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
    )

    assert result.source_channel == SourceChannel.TALLY_NCE_XML
    assert [(row.ledger_name, row.closing_balance) for row in result.ledgers] == [
        ("Cash", -1000),
        ("Capital", 1000),
    ]
    assert {row.source_channel for row in result.ledgers} == {SourceChannel.TALLY_NCE_XML}
    assert result.trade_receivables[0].party_name == "Alpha Customer"
    assert result.trade_receivables[0].bill_number == "A-1"
    assert result.trade_receivables[0].outstanding_amount == 250
    assert result.trade_receivables[0].source_channel == SourceChannel.TALLY_NCE_XML


def test_tally_stock_summary_is_extracted_when_inventory_file_is_present() -> None:
    stock_xml = b"""
    <ENVELOPE>
      <STOCKITEM>
        <STOCKITEMNAME>Finished Goods</STOCKITEMNAME>
        <PARENT>Trading Stock</PARENT>
        <OPENINGQTY>10</OPENINGQTY>
        <OPENINGVALUE>1000</OPENINGVALUE>
        <CLOSINGQTY>12</CLOSINGQTY>
        <CLOSINGVALUE>1200</CLOSINGVALUE>
      </STOCKITEM>
    </ENVELOPE>
    """

    result = parse_tally_import(
        ledger_master_xml=LEDGER_MASTER_XML,
        stock_summary_xml=stock_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="HUF",
    )

    assert len(result.stock_summary) == 1
    assert result.stock_summary[0].item_name == "Finished Goods"
    assert result.stock_summary[0].closing_value == 1200


def test_tally_nce_xml_is_optional_and_warns_for_unsupported_entity_types() -> None:
    result = parse_tally_import(
        nce_xml=LEDGER_MASTER_XML,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="TRUST_REGISTERED",
    )

    assert result.source_channel == SourceChannel.TALLY_NCE_XML
    assert result.ledgers[0].ledger_name == "Cash"
    assert result.issues[0].code == "TALLY_NCE_XML_ENTITY_UNSUPPORTED"
    assert result.issues[0].severity == "WARNING"


def test_tally_trial_balance_fallback_requires_manual_opening_balances() -> None:
    trial_balance_xml = b"""
    <ENVELOPE>
      <LEDGER>
        <NAME>Cash</NAME>
        <PARENT>Cash-in-Hand</PARENT>
        <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
      </LEDGER>
      <LEDGER>
        <NAME>Capital</NAME>
        <PARENT>Capital Account</PARENT>
        <CLOSINGBALANCE>1000</CLOSINGBALANCE>
      </LEDGER>
    </ENVELOPE>
    """

    result = parse_tally_import(
        trial_balance_xml=trial_balance_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
    )

    assert result.ledgers[0].opening_balance is None
    assert result.issues[0].code == "TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED"


def test_tally_trial_balance_export_response_parses_official_dsp_rows() -> None:
    trial_balance_xml = b"""
    <ENVELOPE>
      <DSPACCNAME>
        <DSPDISPNAME>Current Liabilities</DSPDISPNAME>
      </DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT>
          <DSPCLDRAMTA></DSPCLDRAMTA>
        </DSPCLDRAMT>
        <DSPCLCRAMT>
          <DSPCLCRAMTA>1526292.00</DSPCLCRAMTA>
        </DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME>
        <DSPDISPNAME>Current Assets</DSPDISPNAME>
      </DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT>
          <DSPCLDRAMTA>-43092.00</DSPCLDRAMTA>
        </DSPCLDRAMT>
        <DSPCLCRAMT>
          <DSPCLCRAMTA></DSPCLCRAMTA>
        </DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME>
        <DSPDISPNAME>Sales Accounts</DSPDISPNAME>
      </DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT>
          <DSPCLDRAMTA></DSPCLDRAMTA>
        </DSPCLDRAMT>
        <DSPCLCRAMT>
          <DSPCLCRAMTA>36000.00</DSPCLCRAMTA>
        </DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME>
        <DSPDISPNAME>Purchase Accounts</DSPDISPNAME>
      </DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT>
          <DSPCLDRAMTA>-1521000.00</DSPCLDRAMTA>
        </DSPCLDRAMT>
        <DSPCLCRAMT>
          <DSPCLCRAMTA></DSPCLCRAMTA>
        </DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME>
        <DSPDISPNAME>Indirect Expenses</DSPDISPNAME>
      </DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT>
          <DSPCLDRAMTA></DSPCLDRAMTA>
        </DSPCLDRAMT>
        <DSPCLCRAMT>
          <DSPCLCRAMTA>1800.00</DSPCLCRAMTA>
        </DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    result = parse_tally_import(
        trial_balance_xml=trial_balance_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
    )

    ledger_balances = [
        (row.ledger_name, row.opening_balance, row.closing_balance) for row in result.ledgers
    ]
    assert ledger_balances == [
        ("Current Liabilities", None, 1526292),
        ("Current Assets", None, -43092),
        ("Sales Accounts", None, 36000),
        ("Purchase Accounts", None, -1521000),
        ("Indirect Expenses", None, 1800),
    ]
    assert result.issues[0].code == "TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED"


def test_tally_trial_balance_report_prunes_subtotals_and_preserves_signed_cells() -> None:
    trial_balance_xml = b"""
    <ENVELOPE>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>300.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Partner A</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>100.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Partner B</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>200.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Sales Accounts</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>90.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Sales Bills to Make</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>-10.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Sales</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>100.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Purchase Accounts</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>-390.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Purchase Bills to Come</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>10.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Purchase</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>-400.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    result = parse_tally_import(
        trial_balance_xml=trial_balance_xml,
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
    )

    assert [(row.ledger_name, row.closing_balance) for row in result.ledgers] == [
        ("Partner A", 100.0),
        ("Partner B", 200.0),
        ("Sales Bills to Make", -10.0),
        ("Sales", 100.0),
        ("Purchase Bills to Come", 10.0),
        ("Purchase", -400.0),
    ]


def test_excel_csv_import_validates_debit_credit_columns_and_signed_convention() -> None:
    csv_bytes = (
        b"Ledger Name,Parent Group,Debit,Credit,Opening Balance\n"
        b"Cash,Cash-in-Hand,1000,,\n"
        b"Capital,Capital Account,,1000,100\n"
    )

    result = parse_excel_csv_import("trial-balance.csv", csv_bytes)

    assert result.source_channel == SourceChannel.EXCEL_CSV
    assert [(row.ledger_name, row.closing_balance) for row in result.ledgers] == [
        ("Cash", -1000),
        ("Capital", 1000),
    ]

    with pytest.raises(ImportHardBlock) as negative_exc:
        parse_excel_csv_import("bad.csv", b"Ledger Name,Debit,Credit\nCash,-1,\n")
    assert negative_exc.value.issue.code == "NEGATIVE_DEBIT_CREDIT_AMOUNT"

    with pytest.raises(ImportHardBlock) as convention_exc:
        parse_excel_csv_import("signed.csv", b"Ledger Name,Closing Balance\nCash,1000\n")
    assert convention_exc.value.issue.code == "SIGNED_BALANCE_CONVENTION_REQUIRED"

    signed = parse_excel_csv_import(
        "signed.csv",
        b"Ledger Name,Closing Balance\nCash,1000\n",
        positive_values_represent=BalanceConvention.DEBIT,
    )
    assert signed.ledgers[0].closing_balance == -1000


def test_excel_csv_import_rejects_non_numeric_debit_credit_instead_of_treating_it_as_zero() -> None:
    with pytest.raises(ImportHardBlock) as exc_info:
        parse_excel_csv_import(
            "trial-balance.csv",
            b"Ledger Name,Debit,Credit\nCash,not available,\nCapital,,0\n",
        )

    assert exc_info.value.issue.code == "INVALID_AMOUNT"
    assert "Cash" in exc_info.value.issue.message

    with pytest.raises(ImportHardBlock) as opening_exc:
        parse_excel_csv_import(
            "trial-balance.csv",
            b"Ledger Name,Debit,Credit,Opening Balance\nCash,1000,,unknown\nCapital,,1000,1000\n",
        )
    assert opening_exc.value.issue.code == "INVALID_AMOUNT"


def test_excel_csv_import_accepts_utf16_text_exported_by_excel() -> None:
    content = "Ledger Name\tDebit\tCredit\nCash\t1000\t\nCapital\t\t1000\n"

    result = parse_excel_csv_import("trial-balance.tsv", content.encode("utf-16"))

    assert [(row.ledger_name, row.closing_balance) for row in result.ledgers] == [
        ("Cash", -1000),
        ("Capital", 1000),
    ]


def test_excel_xlsx_upload_is_accepted() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Ledger Name", "Debit", "Credit"])
    sheet.append(["Cash", 1000, None])
    sheet.append(["Capital", None, 1000])
    stream = BytesIO()
    workbook.save(stream)

    result = parse_excel_csv_import("trial-balance.xlsx", stream.getvalue())

    assert [row.ledger_name for row in result.ledgers] == ["Cash", "Capital"]


def test_unrecognised_excel_csv_format_is_hard_blocked() -> None:
    with pytest.raises(ImportHardBlock) as exc:
        parse_excel_csv_import("trial-balance.txt", b"Ledger Name,Debit,Credit\nCash,1,\n")

    assert exc.value.issue.code == "UNRECOGNISED_FILE_FORMAT"
