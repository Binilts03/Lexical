import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "../test/setup";
import { ScheduleEditor } from "./ScheduleEditor";
import type { StructuredSchedule } from "../workflow/notes";

describe("ScheduleEditor accessibility", () => {
  afterEach(cleanup);

  it("names deferred-tax and receivables-ageing cells with their row and column", async () => {
    const user = userEvent.setup();
    const { rerender } = renderSchedule("note_6", {
      deferred_tax_schedule: { assets: {}, liabilities: {} },
    });

    expect(screen.getByRole("spinbutton", { name: "Deferred tax assets, Expenses allowable on payment, Opening current year" })).toBeInTheDocument();

    rerender(<ScheduleEditor noteKey="note_16" schedule={{ ageing: {} } as StructuredSchedule} onChange={vi.fn()} />);
    const ageingButton = screen.getByRole("button", { name: "ICAI ageing" });
    expect(ageingButton).toHaveAttribute("aria-pressed", "false");
    await user.click(ageingButton);
    expect(ageingButton).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("spinbutton", { name: "Not due / over six months, Secured considered good" })).toBeInTheDocument();
  });

  it.each([
    ["note_27", { contingent_liabilities_details: { applicable: true, no_items: false, claims_not_acknowledged: [{ description: "Claim", amount_cy: "1", amount_py: "2" }] } }, "Remove Claims not acknowledged row 1"],
    ["note_28", { related_party_details: { applicable: true, no_transactions: false, parties: [{ name: "Party", relationship: "Owner" }] } }, "Remove related party 1"],
    ["note_29", { events_after_reporting_period: { applicable: true, no_events: false, adjusting_events: [{ description: "Event", financial_effect: "Effect", amount_cy: "1" }] } }, "Remove Adjusting events row 1"],
    ["note_30", { segment_information: { applicable: true, as17_exempt: false, segments: [{ name: "Segment", revenue_cy: "1", result_cy: "2", assets_cy: "3", liabilities_cy: "4" }] } }, "Remove segment 1"],
  ])("provides names for every editable cell and removal action in %s", (noteKey, schedule, removeName) => {
    renderSchedule(noteKey, schedule);

    for (const control of [...screen.queryAllByRole("textbox"), ...screen.queryAllByRole("spinbutton")]) {
      expect(control).toHaveAccessibleName();
    }
    expect(screen.getByRole("button", { name: removeName })).toBeInTheDocument();
  });
});

function renderSchedule(noteKey: string, schedule: Record<string, unknown>) {
  return render(<ScheduleEditor noteKey={noteKey} schedule={schedule as StructuredSchedule} onChange={vi.fn()} />);
}
