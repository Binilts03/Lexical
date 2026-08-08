import { noteUpdatePayload } from "./notes";

describe("noteUpdatePayload", () => {
  it("returns note_1/note_2 payloads without a schedules wrapper", () => {
    expect(noteUpdatePayload("note_1", 1, { legal_name: "Demo" })).toEqual({
      note_1: { legal_name: "Demo" },
    });
    expect(noteUpdatePayload("note_2", 2, { basis_of_preparation: "Accrual" })).toEqual({
      note_2: { basis_of_preparation: "Accrual" },
    });
  });

  it("wraps other notes in schedules and includes manual_fields", () => {
    const payload = noteUpdatePayload("note_27", 27, { summary: "Pending cases" });
    expect(payload).toEqual({
      schedules: {
        note_27: { manual_fields: { summary: "Pending cases" } },
      },
    });
  });

  it("merges structured schedule data into the schedule entry", () => {
    const structured = {
      borrowings: [
        {
          lender_name: "Bank",
          classification: "long_term" as const,
          security_status: "secured" as const,
          amount_cy: 100000,
        },
      ],
    };
    const payload = noteUpdatePayload("note_5", 5, { security_terms: "Hypothecation" }, structured);
    expect(payload).toEqual({
      schedules: {
        note_5: {
          manual_fields: { security_terms: "Hypothecation" },
          borrowings: structured.borrowings,
        },
      },
    });
  });

  it("omits null and undefined values from the structured schedule", () => {
    const payload = noteUpdatePayload("note_3", 3, {}, { note_3a: undefined as unknown as { partners: [] }, note_3b: { partners: [] } });
    expect(payload.schedules.note_3).toEqual({
      manual_fields: {},
      note_3b: { partners: [] },
    });
  });
});
