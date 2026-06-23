from dataclasses import dataclass, field
from enum import StrEnum


class DisclosureTrigger(StrEnum):
    CONTINGENCIES = "CONTINGENCIES"
    RELATED_PARTIES = "RELATED_PARTIES"
    EVENTS_AFTER_REPORTING_PERIOD = "EVENTS_AFTER_REPORTING_PERIOD"
    SEGMENTS = "SEGMENTS"


@dataclass(frozen=True)
class NoteDefinition:
    number: int
    title: str
    visible: bool
    hidden_reason: str | None = None


@dataclass(frozen=True)
class NoteApplicabilityContext:
    is_msme: bool = False
    as18_as28_exempt: bool = False
    as22_deferred_tax_exemption_availed: bool = False
    additional_disclosures: frozenset[DisclosureTrigger] = field(default_factory=frozenset)


@dataclass(frozen=True)
class NoteApplicability:
    by_number: dict[int, NoteDefinition]

    @property
    def visible_notes(self) -> list[NoteDefinition]:
        return [note for note in self.by_number.values() if note.visible]


_NOTE_TITLES: dict[int, str] = {
    1: "Brief About the Entity",
    2: "Summary of Significant Accounting Policies",
    3: "Owners'/Partners' Capital and Current Accounts",
    4: "Reserves and Surplus",
    5: "Borrowings",
    6: "Deferred Tax",
    7: "Other Long-Term Liabilities",
    8: "Provisions",
    9: "Trade Payables",
    10: "Other Current Liabilities",
    11: "Property, Plant and Equipment and Intangible Assets",
    12: "Investments",
    13: "Loans and Advances",
    14: "Other Non-Current Assets",
    15: "Inventories",
    16: "Trade Receivables",
    17: "Cash and Bank Balances",
    18: "Other Current Assets",
    19: "Revenue from Operations",
    20: "Other Income",
    21: "Cost of Material Consumed / Purchases of Stock-in-Trade",
    22: "Changes in Inventories",
    23: "Employee Benefits Expense",
    24: "Finance Costs",
    25: "Depreciation and Amortization Expense",
    26: "Other Expenses",
    27: "Contingent Liabilities and Commitments",
    28: "Related Party Disclosures",
    29: "Events After the Reporting Period",
    30: "Segment Reporting",
}


def build_note_applicability(context: NoteApplicabilityContext) -> NoteApplicability:
    notes = {
        number: NoteDefinition(number=number, title=title, visible=number in {1, 2})
        for number, title in _NOTE_TITLES.items()
    }

    if context.as22_deferred_tax_exemption_availed and context.is_msme:
        notes[6] = NoteDefinition(
            6,
            _NOTE_TITLES[6],
            visible=False,
            hidden_reason="MSME availed AS 22 deferred tax exemption",
        )

    if DisclosureTrigger.CONTINGENCIES in context.additional_disclosures:
        notes[27] = NoteDefinition(27, _NOTE_TITLES[27], visible=True)

    if DisclosureTrigger.RELATED_PARTIES in context.additional_disclosures:
        if context.is_msme and context.as18_as28_exempt:
            notes[28] = NoteDefinition(
                28,
                _NOTE_TITLES[28],
                visible=False,
                hidden_reason="MSME qualifies for AS 18 exemption",
            )
        else:
            notes[28] = NoteDefinition(28, _NOTE_TITLES[28], visible=True)

    if DisclosureTrigger.EVENTS_AFTER_REPORTING_PERIOD in context.additional_disclosures:
        notes[29] = NoteDefinition(29, _NOTE_TITLES[29], visible=True)

    if DisclosureTrigger.SEGMENTS in context.additional_disclosures:
        if context.is_msme:
            notes[30] = NoteDefinition(
                30,
                _NOTE_TITLES[30],
                visible=False,
                hidden_reason="AS 17 segment reporting is not applicable to MSMEs",
            )
        else:
            notes[30] = NoteDefinition(30, _NOTE_TITLES[30], visible=True)

    return NoteApplicability(by_number=notes)
