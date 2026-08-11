import { describe, expect, it } from "vitest";
import { money } from "./format";

describe("money", () => {
  it("groups and rounds decimal strings without losing large exact values", () => {
    expect(money("9007199254740993.255")).toBe("9,00,71,99,25,47,40,993.26");
    expect(money("-0.004")).toBe("0.00");
  });
});
