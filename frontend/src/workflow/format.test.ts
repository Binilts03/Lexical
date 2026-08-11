import "../test/setup";
import { ApiError } from "../api/client";
import { errorMessage } from "./format";

describe("errorMessage", () => {
  it("shows an accountant-readable validation detail without backend transport jargon", () => {
    expect(errorMessage(new ApiError("Backend request failed", 422, {
      detail: "Auditors' remuneration is required before Note 26 can be submitted.",
    }))).toBe("Auditors' remuneration is required before Note 26 can be submitted.");
  });
});
