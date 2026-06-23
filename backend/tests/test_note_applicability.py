from app.domain.note_applicability import (
    DisclosureTrigger,
    NoteApplicabilityContext,
    build_note_applicability,
)


def test_notes_1_and_2_are_always_present_and_fixed_numbers_are_preserved() -> None:
    notes = build_note_applicability(NoteApplicabilityContext())

    assert notes.by_number[1].visible is True
    assert notes.by_number[1].title == "Brief About the Entity"
    assert notes.by_number[2].visible is True
    assert notes.by_number[6].number == 6


def test_msme_as22_exemption_hides_deferred_tax_without_renumbering() -> None:
    notes = build_note_applicability(
        NoteApplicabilityContext(is_msme=True, as22_deferred_tax_exemption_availed=True)
    )

    assert notes.by_number[6].visible is False
    assert notes.by_number[6].hidden_reason == "MSME availed AS 22 deferred tax exemption"
    assert notes.by_number[7].number == 7


def test_large_entity_related_party_and_segment_notes_are_applicable() -> None:
    notes = build_note_applicability(
        NoteApplicabilityContext(
            is_msme=False,
            additional_disclosures=frozenset(
                {DisclosureTrigger.RELATED_PARTIES, DisclosureTrigger.SEGMENTS}
            ),
        )
    )

    assert notes.by_number[28].visible is True
    assert notes.by_number[30].visible is True


def test_small_msme_hides_as18_and_as17_additional_notes() -> None:
    notes = build_note_applicability(
        NoteApplicabilityContext(
            is_msme=True,
            as18_as28_exempt=True,
            additional_disclosures=frozenset(
                {DisclosureTrigger.RELATED_PARTIES, DisclosureTrigger.SEGMENTS}
            ),
        )
    )

    assert notes.by_number[28].visible is False
    assert notes.by_number[30].visible is False


def test_additional_disclosures_start_at_fixed_numbers_after_note_26() -> None:
    notes = build_note_applicability(
        NoteApplicabilityContext(
            additional_disclosures=frozenset(
                {DisclosureTrigger.CONTINGENCIES, DisclosureTrigger.EVENTS_AFTER_REPORTING_PERIOD}
            )
        )
    )

    assert notes.by_number[27].title == "Contingent Liabilities and Commitments"
    assert notes.by_number[27].visible is True
    assert notes.by_number[29].title == "Events After the Reporting Period"
    assert notes.by_number[29].visible is True
