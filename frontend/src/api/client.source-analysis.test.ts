import { EngineApi } from "./client";
import type { SourceAnalysisResponse } from "./types";
import "../test/setup";

describe("EngineApi source analysis", () => {
  it("sends the source as the raw request body with explicit purpose and format", async () => {
    const response: SourceAnalysisResponse = {
      analysis_token: "token",
      analysis: {
        currency: "INR",
        expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        available_targets: [],
        facts: [],
        ignored_period_labels: [],
        issues: [],
        ledgers: [],
        sheets: [],
        unmapped_lines: [],
        purpose: "CURRENT_TRIAL_BALANCE",
        raw_file_retained: false,
        source_format: "XLSX",
        unit: "RUPEES",
      },
    };
    const request = vi.fn().mockResolvedValue(new Response(JSON.stringify(response), { headers: { "Content-Type": "application/json" }, status: 200 }));
    vi.stubGlobal("fetch", request);
    const api = new EngineApi({ accessToken: "access", apiBaseUrl: "", currentUserId: "user-1", engagementId: "engagement-1", tenantId: "tenant-1" });
    const file = new File(["workbook-bytes"], "trial-balance.xlsx", { type: "application/octet-stream" });

    await api.analyzeSource(file, "CURRENT_TRIAL_BALANCE", "XLSX", "DEBIT", true);

    expect(request).toHaveBeenCalledWith(
      "/engine/engagements/engagement-1/source-analysis?preprocessing_acknowledged=true&purpose=CURRENT_TRIAL_BALANCE&source_format=XLSX&positive_values_represent=DEBIT",
      expect.objectContaining({
        body: file,
        headers: expect.objectContaining({
          Authorization: "Bearer access",
          "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }),
        method: "POST",
      }),
    );
    expect(request.mock.calls[0][1].body).not.toBeInstanceOf(FormData);
  });
});
