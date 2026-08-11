import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState } from "../api/types";
import "../test/setup";
import { EngagementProfileForm } from "./EngagementProfileForm";

describe("EngagementProfileForm", () => {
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
});

function state(): EngagementState {
  return {
    entity: {
      cash_flow_included: false,
      constitution: "PROPRIETORSHIP",
      name: "Demo Entity",
      preparation_profile: { operations: {}, ownership: {} },
      rounding_basis: "FULL_RUPEES",
    },
    meta: { engagement_id: "engagement-1", entity_id: "entity-1", statement_basis: "ACTUAL", status: "DRAFT", tenant_id: "tenant-1" },
  } as unknown as EngagementState;
}
