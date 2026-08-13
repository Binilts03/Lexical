import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState } from "../api/types";
import "../test/setup";
import { EngagementProfileForm } from "./EngagementProfileForm";

describe("EngagementProfileForm", () => {
  it("uses a responsive entity-facts grid instead of an inline fixed column layout", () => {
    const { container } = render(<EngagementProfileForm busy={false} canPrepare onUpdateState={vi.fn()} state={state()} />);

    expect(container.querySelector(".entity-facts-grid")).toBeInTheDocument();
    expect(container.querySelector(".entity-facts-grid")).not.toHaveAttribute("style");
  });

  it("shows local progress and keeps the saved confirmation after canonical state refresh", async () => {
    const user = userEvent.setup();
    let finishSave: ((value: boolean) => void) | undefined;
    const onUpdateState = vi.fn(() => new Promise<boolean>((resolve) => { finishSave = resolve; }));
    const engagementState = state();
    const { rerender } = render(<EngagementProfileForm busy={false} canPrepare onUpdateState={onUpdateState} state={engagementState} />);

    await user.click(screen.getByRole("button", { name: "Save entity facts" }));
    expect(screen.getByRole("button", { name: "Saving entity facts" })).toBeDisabled();

    rerender(<EngagementProfileForm busy canPrepare onUpdateState={onUpdateState} state={{ ...engagementState, entity: { ...engagementState.entity } }} />);
    finishSave?.(true);
    expect(await screen.findByRole("status")).toHaveTextContent("Entity facts saved");

    rerender(<EngagementProfileForm busy={false} canPrepare onUpdateState={onUpdateState} state={{ ...engagementState, entity: { ...engagementState.entity } }} />);
    expect(screen.getByRole("status")).toHaveTextContent("Entity facts saved");
  });

  it("does not serialize unanswered facts as false", async () => {
    const user = userEvent.setup();
    const onUpdateState = vi.fn().mockResolvedValue(true);
    render(<EngagementProfileForm busy={false} canPrepare onUpdateState={onUpdateState} state={state()} />);

    await user.selectOptions(screen.getByLabelText("Sells goods"), "yes");
    await user.click(screen.getByRole("button", { name: "Save entity facts" }));

    expect(onUpdateState).toHaveBeenCalledWith(expect.objectContaining({
      preparation_profile: {
        operations: { sells_goods: true },
        ownership: {},
      },
    }));
    expect(onUpdateState.mock.calls[0][0]).not.toHaveProperty("msme_criteria");
  });

  it("submits the five criteria for backend MSME determination", async () => {
    const user = userEvent.setup();
    const onUpdateState = vi.fn().mockResolvedValue(true);
    render(<EngagementProfileForm busy={false} canPrepare onUpdateState={onUpdateState} state={state()} />);

    await user.selectOptions(screen.getByLabelText("Securities are not listed or being listed"), "yes");
    await user.selectOptions(screen.getByLabelText("Entity is not a bank, financial institution, or insurer"), "yes");
    await user.type(screen.getByLabelText("Prior-period turnover (₹ crore)"), "40");
    await user.type(screen.getByLabelText("Maximum prior-period borrowings (₹ crore)"), "8");
    await user.selectOptions(screen.getByLabelText("Entity is not a holding/subsidiary of a non-MSME"), "yes");
    await user.click(screen.getByRole("button", { name: "Save entity facts" }));

    expect(onUpdateState).toHaveBeenCalledWith(expect.objectContaining({
      msme_criteria: {
        securities_not_listed: true,
        not_bank_fi_insurance: true,
        turnover_crore: 40,
        borrowings_crore: 8,
        not_holding_subsidiary_of_non_msme: true,
      },
    }));
  });
});

function state(): EngagementState {
  return {
    entity: {
      cash_flow_included: false,
      constitution: "PROPRIETORSHIP",
      name: "Demo Entity",
      msme_determination: { criteria_answers: {}, determined: false, is_msme: false },
      preparation_profile: { operations: {}, ownership: {} },
      rounding_basis: "FULL_RUPEES",
    },
    meta: { engagement_id: "engagement-1", entity_id: "entity-1", status: "DRAFT", tenant_id: "tenant-1" },
  } as unknown as EngagementState;
}
