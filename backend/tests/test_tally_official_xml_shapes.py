from datetime import date

import pytest

from app.domain.imports.models import ImportHardBlock, SourceChannel
from app.domain.imports.tally_xml import parse_tally_import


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
            <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
            <DSPCLCRAMT><DSPCLCRAMTA>100000.00</DSPCLCRAMTA></DSPCLCRAMT>
          </DSPACCINFO>
          <DSPACCNAME><DSPDISPNAME>Cash-in-Hand</DSPDISPNAME></DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMT><DSPCLDRAMTA>100000.00</DSPCLDRAMTA></DSPCLDRAMT>
            <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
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
        <DSPCLDRAMT><DSPCLDRAMTA>300.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Computer</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>100.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Furniture</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>200.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>300.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    result = parse_tally_import(
        engagement_period_end=date(2026, 3, 31),
        entity_constitution="PROPRIETORSHIP",
        trial_balance_xml=trial_balance_response,
    )

    assert [
        (row.ledger_name, row.source_parent_group, row.closing_balance)
        for row in result.ledgers
    ] == [
        ("Computer", "Fixed Assets", -100.0),
        ("Furniture", "Fixed Assets", -200.0),
        ("Capital Account", None, 300.0),
    ]
