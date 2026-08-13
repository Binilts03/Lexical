import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EngineApi } from "./api/client";
import { App } from "./App";
import type { EngagementState, SourceAnalysisResponse } from "./api/types";
import "./test/setup";

afterEach(() => {
  localStorage.clear();
  document.cookie = "nce.csrf_token=; Max-Age=0; path=/";
  window.history.pushState(null, "", "/");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("CA financial statement preparation workflow", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(() =>
        new Response(JSON.stringify({ schema_id: "test", service: "engine", status: "ok" }), {
          headers: { "Content-Type": "application/json" },
          status: 200,
        }),
      ),
    );
  });

  it("shows only client-centered workflow pages and hides backend ids from the accountant", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/health", expect.any(Object)));

    ["Setup", "Sources", "Mapping", "Prepare", "Validate", "Review", "Finalise"].forEach((stage) => {
      expect(screen.getByRole("button", { name: stage })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "Setup" }));
    expect(screen.getByLabelText("Client")).toBeInTheDocument();
    await user.click(screen.getByText("Assignment"));
    expect(screen.getByLabelText("Assign processor")).toBeInTheDocument();
    expect(screen.getByText("Reviewer (optional)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Tenant ID")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Engagement ID")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Current user ID")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Admin email")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Processor password")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Processor password")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Reviewer password")).not.toBeInTheDocument();
    expect(screen.queryByText("Connection")).not.toBeInTheDocument();
    expect(screen.queryByText("API Base")).not.toBeInTheDocument();
    expect(screen.queryByText("Bearer Token")).not.toBeInTheDocument();
    expect(screen.queryByText(/S K & Co\./)).not.toBeInTheDocument();
    expect(screen.getByText("Developed by CA Binil Thomas Scaria")).toBeInTheDocument();
  });

  it("makes the left menu navigable instead of decorative", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Dashboard" }));
    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Clients" }));
    expect(screen.getByRole("heading", { name: "Clients" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Client engagements" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Engagements" }));
    expect(await screen.findByRole("heading", { name: "Sources" })).toBeInTheDocument();
  });

  it("keeps each workflow purpose on its own screen", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Sources" })).toBeInTheDocument();
    await waitFor(() => expect(window.location.pathname).toBe("/upload"));
    expect(screen.queryByRole("heading", { name: "Preparation" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Prepare" }));

    expect(screen.getByRole("heading", { name: "Preparation" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/workflow/user-data");
    expect(screen.queryByRole("heading", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("keeps login and first-engagement setup on separate public routes", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Client")).not.toBeInTheDocument();

    expect(screen.getByText("Developed by CA Binil Thomas Scaria")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(window.location.pathname).toBe("/signup");
    expect(screen.getByRole("heading", { name: "Create workspace" })).toBeInTheDocument();
    expect(screen.getByLabelText("Firm Name")).toBeInTheDocument();
  });

  it("shows sign-in failures on the login page", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/login")) {
          return new Response(JSON.stringify({ detail: "Invalid email or password." }), {
            headers: { "Content-Type": "application/json" },
            status: 401,
          });
        }
        return new Response(JSON.stringify({ schema_id: "test", service: "engine", status: "ok" }), {
          headers: { "Content-Type": "application/json" },
          status: 200,
        });
      }),
    );
    render(<App />);

    await user.type(screen.getByLabelText("Email"), "ca@example.test");
    await user.type(screen.getByLabelText("Password"), "wrong-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Sign in failed. Invalid email or password.")).toBeInTheDocument();
  });

  it("uses the tenant returned by /auth/me before loading engagements after sign-in", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo | URL) => {
        const url = String(input);
        const body = url.endsWith("/auth/login")
          ? { access_token: "access", csrf_token: "csrf", expires_in: 1800, token_type: "bearer" }
          : url.endsWith("/auth/me")
            ? { email: "ca@example.test", firm_name: "Firm", name: "CA", role: "firm_admin", tenant_id: "tenant/from-me", user_id: "user/from-me" }
            : url.endsWith("/engine/engagements?include_archived=true")
              ? []
              : url.endsWith("/engine/entities?include_archived=true") || url.includes("include_inactive=true")
                ? []
              : { schema_id: "test", service: "engine", status: "ok" };
        return new Response(JSON.stringify(body), {
          headers: { "Content-Type": "application/json" },
          status: 200,
        });
      }),
    );
    render(<App />);

    await user.type(screen.getByLabelText("Email"), "ca@example.test");
    await user.type(screen.getByLabelText("Password"), "correct-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "/engine/engagements?include_archived=true",
        expect.objectContaining({ headers: expect.objectContaining({ Authorization: "Bearer access" }) }),
      ),
    );
    expect(fetch).not.toHaveBeenCalledWith(
      expect.stringContaining("tenant_id="),
      expect.anything(),
    );
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add first client" })).toBeInTheDocument();
    expect(screen.queryByText("No source balances have been imported.")).not.toBeInTheDocument();
    expect(screen.queryByText("FY 2025-26")).not.toBeInTheDocument();
  });

  it("creates an account without creating a client or engagement", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo | URL) => {
        const url = String(input);
        const body = url.endsWith("/auth/signup")
          ? { access_token: "access", csrf_token: "csrf", expires_in: 1800, token_type: "bearer" }
          : url.endsWith("/auth/me")
            ? { email: "admin@example.test", firm_name: "Example Firm", name: "Admin", role: "firm_admin", tenant_id: "tenant-1", user_id: "user-1" }
            : url.endsWith("/engine/engagements?include_archived=true") || url.endsWith("/engine/entities?include_archived=true") || url.includes("/users?include_inactive=true")
              ? []
              : url.endsWith("/billing/status")
                ? { can_purchase: false, enabled: false, plans: [], subscription_ends_at: null, subscription_status: "trial" }
                : { schema_id: "test", service: "engine", status: "ok" };
        return new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, status: url.endsWith("/auth/signup") ? 201 : 200 });
      }),
    );
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Sign up" }));
    await user.type(screen.getByLabelText("Firm Name"), "Example Firm");
    await user.type(screen.getByLabelText("Firm Admin"), "Admin");
    await user.type(screen.getByLabelText("Admin Email"), "admin@example.test");
    await user.type(screen.getByLabelText("Admin Password"), "correct-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("heading", { name: "Clients" })).toBeInTheDocument();
    const calls = vi.mocked(fetch).mock.calls;
    expect(calls.some(([url]) => String(url).endsWith("/auth/signup"))).toBe(true);
    expect(calls.some(([url, init]) => /\/engine\/(tenants|users|entities|engagements)$/.test(String(url)) && init?.method === "POST")).toBe(false);
    expect(screen.getByRole("button", { name: "Save client" })).toBeDisabled();
    expect(screen.queryByText("FY 2025-26")).not.toBeInTheDocument();
  });

  it("does not request the firm user directory when a reviewer signs in", async () => {
    const state = sampleState();
    mockStateFetch(state, { me: reviewerUser() });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Sources" })).toBeInTheDocument();
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes("/users?include_inactive=true"))).toBe(false);
  });

  it("loads each firm resource once while restoring an authenticated session", async () => {
    mockStateFetch(sampleState());

    render(<App />);

    expect(await screen.findByRole("heading", { name: "Sources" })).toBeInTheDocument();
    const requested = vi.mocked(fetch).mock.calls.map(([url]) => String(url));
    expect(requested.filter((url) => url.endsWith("/engine/engagements?include_archived=true"))).toHaveLength(1);
    expect(requested.filter((url) => url.endsWith("/engine/entities?include_archived=true"))).toHaveLength(1);
    expect(requested.filter((url) => url.includes("/users?include_inactive=true"))).toHaveLength(1);
  });

  it("hydrates saved signing details from the selected engagement", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    Object.assign(state.entity, {
      ca_details: {
        ca_name: "CA Anjali Menon",
        date: "2025-07-15",
        firm_registration_number: "FRN00991",
        membership_number: "123456",
        place: "Kochi",
        udin: "1234567890ABCDEFGH",
      },
      signatories: [{ date: "2025-07-15", designation: "Proprietor", name: "Ravi Kumar", place: "Kochi" }],
    });
    mockStateFetch(state);

    render(<App />);
    await user.click(await screen.findByRole("button", { name: "Finalise" }));

    await waitFor(() => expect(screen.getByLabelText("Entity signatory")).toHaveValue("Ravi Kumar"), { timeout: 3000 });
    expect(screen.getByLabelText("Designation")).toHaveValue("Proprietor");
    expect(screen.getByLabelText("CA name")).toHaveValue("CA Anjali Menon");
    expect(screen.getByLabelText("Membership number")).toHaveValue("123456");
    expect(screen.getByLabelText("UDIN")).toHaveValue("1234567890ABCDEFGH");
  });

  it("loads a selected engagement in one action without carrying another client's note draft", async () => {
    const user = userEvent.setup();
    const first = sampleState();
    first.notes.note_1 = { address: "1 First Client Road", missing_manual_fields: [] };
    const second = sampleState();
    second.meta.engagement_id = "engagement-2";
    second.meta.entity_id = "entity-2";
    second.entity.name = "Second Client";
    second.notes.note_1 = { address: "2 Second Client Road", missing_manual_fields: [] };
    mockStateFetch(first, { additionalState: second });

    render(<App />);
    await user.click(await screen.findByRole("button", { name: /^Prepare/ }));
    const firstAddress = screen.getByLabelText("Address");
    await user.clear(firstAddress);
    await user.type(firstAddress, "Private unsaved value for the first client");

    await user.click(screen.getByRole("button", { name: "Clients" }));
    const secondRow = screen.getAllByRole("row", { name: /Second Client/ }).find((row) => within(row).queryByRole("button", { name: "Open" }));
    if (!secondRow) throw new Error("Second client engagement row not found.");
    await user.click(within(secondRow).getByRole("button", { name: "Open" }));
    await user.click(screen.getByRole("button", { name: "Engagements" }));
    await user.click(screen.getByRole("button", { name: /^Prepare/ }));

    expect(screen.getByLabelText("Address")).toHaveValue("2 Second Client Road");
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => String(url).endsWith("/engine/engagements/engagement-2/state"))).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Save note and working" }));
    await waitFor(() => {
      const update = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url).endsWith("/engine/engagements/engagement-2/state") && init?.method === "PUT");
      expect(update).toBeDefined();
      expect(String(update?.[1]?.body)).not.toContain("Private unsaved value for the first client");
    });
  });

  it("switches clean notes immediately and autosaves a changed note before leaving it", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.notes.note_1 = { address: "1 Saved Road", missing_manual_fields: [] };
    state.notes.note_2 = { missing_manual_fields: ["revenue_recognition_policy"], revenue_recognition_policy: "" };
    mockStateFetch(state);
    const update = vi.spyOn(EngineApi.prototype, "updateState").mockResolvedValue(state);

    render(<App />);
    await user.click(await screen.findByRole("button", { name: /^Prepare/ }));
    await user.click(screen.getByRole("button", { name: /^Note 2 Accounting policies/ }));
    expect(await screen.findByLabelText("Revenue Recognition Policy")).toBeInTheDocument();
    expect(update).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Revenue Recognition Policy"), "Recognise revenue on delivery");
    await user.click(screen.getByRole("button", { name: /^Note 1 Entity information/ }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith(expect.objectContaining({
      note_2: expect.objectContaining({ revenue_recognition_policy: "Recognise revenue on delivery" }),
    }));
    expect(await screen.findByLabelText("Address")).toHaveValue("1 Saved Road");
  });

  it("keeps the current note and its draft when autosave fails", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.notes.note_1 = { address: "1 Saved Road", missing_manual_fields: [] };
    mockStateFetch(state);
    vi.spyOn(EngineApi.prototype, "updateState").mockRejectedValue(new Error("The note could not be saved."));

    render(<App />);
    await user.click(await screen.findByRole("button", { name: /^Prepare/ }));
    await user.clear(screen.getByLabelText("Address"));
    await user.type(screen.getByLabelText("Address"), "Unsaved corrected address");
    await user.click(screen.getByRole("button", { name: /^Note 2 Accounting policies/ }));

    expect((await screen.findAllByRole("alert"))[0]).toHaveTextContent("The note could not be saved.");
    expect(screen.getByRole("heading", { name: "Note 1: Entity information" })).toBeInTheDocument();
    expect(screen.getByLabelText("Address")).toHaveValue("Unsaved corrected address");
  });

  it("redirects protected workflow routes to login when there is no session", async () => {
    window.history.pushState(null, "", "/upload");

    render(<App />);

    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("normalizes unknown authenticated routes to the upload workflow", async () => {
    window.history.pushState(null, "", "/unknown");
    mockStateFetch(sampleState());

    render(<App />);

    await waitFor(() => expect(window.location.pathname).toBe("/upload"));
    expect(screen.getByRole("heading", { name: "Sources" })).toBeInTheDocument();
  });

  it("displays ingestion success and the imported trial balance in a tabular format", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("radio", { name: /Tally/i }));

    expect(screen.getByText("Import Successful")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Imported trial balance" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Particulars" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Bank" })).toBeInTheDocument();
    expect(screen.getByText("Errors")).toBeInTheDocument();
    expect(screen.getByText("Warnings")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Imported trial balance" })).getAllByText("1,000.00")).toHaveLength(4);
  });

  it("shows blocking source-analysis findings without confirming any figures", async () => {
    const user = userEvent.setup();
    const initialState = stateWithoutSourceData();
    mockStateFetch(initialState);
    vi.spyOn(EngineApi.prototype, "analyzeSource").mockResolvedValue(sourceAnalysisResponse({
      issues: [{ code: "TRIAL_BALANCE_NOT_TALLY", message: "Trial balance does not tally by 1822.90.", severity: "HARD_BLOCK" }],
    }));
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("radio", { name: /Tally/i }));
    await user.upload(screen.getByLabelText(/Select trial balance XML/i), new File(["<ENVELOPE />"], "TrialBal.xml", { type: "text/xml" }));
    await user.click(screen.getByRole("checkbox", { name: /intended accounting export/i }));
    await user.click(screen.getByRole("button", { name: "Analyse without retaining file" }));

    expect(await screen.findByRole("heading", { name: "Review proposed import" })).toBeInTheDocument();
    expect(screen.getByText(/Original file deleted after analysis/i)).toBeInTheDocument();
    expect(screen.queryByText("TrialBal.xml")).not.toBeInTheDocument();
    expect(screen.getByText("TRIAL_BALANCE_NOT_TALLY")).toBeInTheDocument();
    expect(screen.getByText("Trial balance does not tally by 1822.90.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm and import source" })).toBeDisabled();
  });

  it("keeps the browser file available for retry after source analysis fails", async () => {
    const user = userEvent.setup();
    mockStateFetch(stateWithoutSourceData());
    vi.spyOn(EngineApi.prototype, "analyzeSource").mockRejectedValue(new Error("Temporary analysis outage."));
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("radio", { name: /^Tally/ }));
    const fileInput = screen.getByLabelText(/Select trial balance XML/i) as HTMLInputElement;
    await user.upload(fileInput, new File(["<ENVELOPE />"], "retry.xml", { type: "text/xml" }));
    expect(screen.getByText(/retry\.xml/)).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: /intended accounting export/i }));
    await user.click(screen.getByRole("button", { name: "Analyse without retaining file" }));

    expect(await screen.findByText(/browser selection is still available for retry/i)).toBeInTheDocument();
    expect(screen.getByText(/retry\.xml/)).toBeInTheDocument();
    expect(fileInput.files?.[0]?.name).toBe("retry.xml");
  });

  it("puts user-provided note data on a separate page from source ingestion", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));

    expect(screen.getByText("Outstanding information")).toBeInTheDocument();
    expect(screen.getAllByText("Not autofilled from source").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Entity information note preview")).toHaveTextContent("Demo Entity");
    expect(screen.queryByLabelText("Trades goods")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Note 27 Contingent liabilities/ }));
    expect(screen.getByText("No imported or user-provided information is available. Complete the applicable fields below.")).toBeInTheDocument();
    expect(screen.getByLabelText("User-provided information")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save note and working" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and open next outstanding item" })).toBeInTheDocument();
    expect(screen.queryByText("Upload XML package")).not.toBeInTheDocument();
  });

  it("shows only applicable policy inputs instead of every empty Note 2 field", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.notes.note_2 = {
      basis_of_preparation: "Prepared on the historical-cost basis.",
      ppe_policy: null,
      revenue_recognition: "",
    };
    state.validations.hard_blockers = [{
      code: "NOTE_2_REVENUE_RECOGNITION_POLICY_REQUIRED",
      message: "Revenue recognition policy is required.",
      remediation: {
        field_key: "revenue_recognition",
        focus: "manual_field",
        label: "Open Note 2 revenue recognition",
        note_key: "note_2",
        surface: "PREPARATION",
      },
      severity: "ERROR",
    }];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: /^Prepare/ }));
    expect(screen.getByLabelText("Address")).toBeInTheDocument();
    expect(screen.queryByLabelText("Brief About Entity")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Note 2 Accounting policies/ }));

    expect(screen.getByLabelText("Basis Of Preparation")).toHaveValue("Prepared on the historical-cost basis.");
    expect(screen.getByLabelText("Revenue Recognition")).toBeInTheDocument();
    expect(screen.queryByLabelText("Ppe Policy")).not.toBeInTheDocument();
  });

  it("shows an exact note save error beside the note actions", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    vi.spyOn(EngineApi.prototype, "updateState").mockRejectedValue(new Error("The address is required before Note 1 can be saved."));
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: "Save note and working" }));

    const feedback = await screen.findByTestId("note-mutation-feedback");
    expect(within(feedback).getByRole("alert")).toHaveTextContent("The address is required before Note 1 can be saved.");
  });

  it("saves once and moves focus to the next outstanding field", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    const nextState = sampleState();
    nextState.notes.note_1 = { address: "1 Test Road", legal_name: "Demo Entity", missing_manual_fields: [] };
    mockStateFetch(state);
    vi.spyOn(EngineApi.prototype, "updateState").mockResolvedValue(nextState);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: "Save and open next outstanding item" }));

    await waitFor(() => expect(screen.getByLabelText("Revenue Recognition Policy")).toHaveFocus());
  });

  it("submits all objectively ready notes in one action", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState());
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: "Submit all ready notes" }));

    await waitFor(() => expect(fetch).toHaveBeenCalledWith(
      "/engine/engagements/engagement-1/notes/submit-ready",
      expect.objectContaining({ method: "POST" }),
    ));
  });

  it("shows prefilled asset workings and calculates depreciation before saving Note 11", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.period = { start: "2024-04-01", end: "2025-03-31" };
    state.applicability.note_11 = true;
    state.note_review.note_11 = { note_number: 11, status: "DRAFT", title: "Property, plant and equipment and intangible assets" };
    state.notes.note_11 = {
      asset_workings: [{
        asset_class: "plant_and_equipment",
        asset_kind: "tangible",
        asset_name: "Production equipment",
        addition_date: "2024-10-01",
        depreciation_method: "SLM",
        depreciation_rate_percent: 10,
        depn_opening_cy: 20000,
        gross_block_additions_cy: 36500,
        gross_block_opening_cy: 100000,
        source: "IMPORTED_ASSET_REGISTER",
      }],
      intangible_assets: {},
      tangible_assets: {},
      title: "Property, plant and equipment and intangible assets",
      visible: true,
    };
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: /Note 11/i }));
    await user.click(screen.getByRole("button", { name: "Asset workings" }));

    expect(screen.getByDisplayValue("Production equipment")).toBeInTheDocument();
    expect(screen.getByDisplayValue("01/10/2024")).toBeInTheDocument();
    expect(screen.getByText("11,820")).toBeInTheDocument();
    expect(screen.getByText((_, element) => element?.tagName === "SMALL" && element.textContent?.includes("Imported") === true)).toBeInTheDocument();
  });

  it("shows disclosure-specific examples in empty borrowing fields", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.applicability.note_5 = true;
    state.note_review.note_5 = { note_number: 5, status: "DRAFT", title: "Borrowings" };
    state.notes.note_5 = {
      borrowings: [{ classification: "long_term", lender_name: "", security_status: "secured" }],
      lease_workings: [],
      title: "Borrowings",
      visible: true,
    };
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: /Note 5 Borrowings/ }));

    expect(screen.getByLabelText("Security terms")).toHaveAttribute("placeholder", expect.stringContaining("First charge"));
    expect(screen.getByLabelText("Repayment terms")).toHaveAttribute("placeholder", expect.stringContaining("36 monthly instalments"));
  });

  it("renders Note 15 in the ICAI inventory format with source evidence", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.period = { start: "2024-04-01", end: "2025-03-31" };
    state.applicability.note_15 = true;
    state.note_review.note_15 = { note_number: 15, status: "DRAFT", title: "Inventories" };
    state.notes.note_15 = {
      inventory_breakup: {
        categories: {
          finished_goods: { current_year: 25000, previous_year: 22000 },
          raw_materials: { current_year: 10000, previous_year: 9000 },
        },
        items: [{ category: "finished_goods", closing_value: 25000, item_name: "Finished unit A", opening_value: 22000, stock_group: "Finished Goods" }],
        total_cy: 35000,
        total_py: 31000,
      },
      title: "Inventories",
      visible: true,
    };
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    await user.click(screen.getByRole("button", { name: /Note 15 Inventories/ }));

    expect(screen.getByLabelText("Inventories note preview")).toHaveTextContent("31/03/2025");
    expect(screen.getByRole("table", { name: "ICAI Note 15 inventory schedule" })).toBeInTheDocument();
    expect(screen.getByText(/goods in transit in the relevant inventory class/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stock item evidence" }));
    expect(screen.getByRole("table", { name: "Imported inventory evidence" })).toHaveTextContent("Finished unit A");
  });

  it("lets the processor preview statements and edit notes before submitting for approval", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.cash_flow_included = true;
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Review" }));

    expect(screen.getByText("Balance Sheet")).toBeInTheDocument();
    expect(screen.getByText("Profit & Loss")).toBeInTheDocument();
    expect(screen.getByText("Cash Flow")).toBeInTheDocument();
    expect(screen.getByText("Notes to financial statements")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open preparation" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save note edits" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit draft for approval" })).toBeInTheDocument();
  });

  it("shows note review status and lets the user respond to review", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.note_review.note_1 = { comment: "Please confirm the registered office address.", note_number: 1, status: "CHANGES_REQUESTED", title: "Entity information" };
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Prepare" }));

    expect(screen.getByText("Review status")).toBeInTheDocument();
    expect(screen.getAllByText("CHANGES_REQUESTED").length).toBeGreaterThan(0);
    expect(screen.getByText("Please confirm the registered office address.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save and submit for review" }));

    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "/engine/engagements/engagement-1/notes/1/submit-review",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const calls = vi.mocked(fetch).mock.calls.map(([url, init]) => [String(url), init?.method]);
    expect(calls.findIndex(([url, method]) => url.endsWith("/state") && method === "PUT")).toBeLessThan(
      calls.findIndex(([url]) => url.endsWith("/notes/1/submit-review")),
    );
  });

  it("shows the NCE format confirmation for entities with another possible prescribed format", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.constitution = "SOCIETY_REGISTERED";
    state.entity.special_format_required = true;
    state.entity.nce_format_confirmed = false;
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Review" }));

    expect(screen.getByText(/specific statutory or NPO format/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm NCE format applies" }));

    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "/engine/engagements/engagement-1/state",
        expect.objectContaining({ method: "PUT" }),
      ),
    );
  });

  it("keeps reviewer comments, approval, and final ICAI output on the final workflow page", async () => {
    const user = userEvent.setup();
    mockStateFetch(sampleState(), { me: reviewerUser() });
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Finalise" }));

    expect(window.location.pathname).toBe("/output");
    expect(screen.getByLabelText("Reviewer comments")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Return to processor" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve draft" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate final Excel" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate final PDF" })).toBeInTheDocument();
  });

  it("matches reviewer and processor export actions to backend permissions", async () => {
    const reviewer = userEvent.setup();
    mockStateFetch(sampleState(), { me: reviewerUser() });
    const { unmount } = render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await reviewer.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByRole("button", { name: "Generate draft Excel" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Submit draft for approval" })).toBeDisabled();

    unmount();
    localStorage.clear();
    vi.clearAllMocks();
    window.history.replaceState({}, "", "/upload");

    const processor = userEvent.setup();
    mockStateFetch(sampleState(), {
      me: { email: "processor@example.test", firm_name: "Demo Firm", name: "Processor", role: "processor", tenant_id: "tenant-1", user_id: "user-1" },
    });
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await processor.click(screen.getByRole("button", { name: "Finalise" }));
    expect(screen.getByRole("button", { name: "Generate final Excel" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Generate final PDF" })).toBeDisabled();
  });

  it("uses LLP framework support to enable exports", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.constitution = "LLP";
    (state.export as Record<string, unknown>).reporting_framework_id = "LLP_ICAI_GN";
    (state.export as Record<string, unknown>).supported_formats = ["XLSX", "PDF"];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Review" }));

    expect(screen.getByRole("button", { name: "Generate draft Excel" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Generate draft PDF" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Finalise" }));
    expect(screen.getByRole("button", { name: "Generate final PDF" })).toBeEnabled();
  });

  it("renders deterministic review findings and counts them as review points", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.validations.review_findings = [
      {
        action: "Capture security terms in Note 5 before finalising.",
        category: "DISCLOSURE_COMPLETENESS",
        code: "SECURED_LOAN_SECURITY_DISCLOSURE_MISSING",
        message: "Security disclosure is missing for secured borrowing Bank Term Loan.",
        severity: "WARNING",
        source: "note_5",
      },
    ];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("radio", { name: /Tally/i }));
    await user.click(screen.getByRole("button", { name: /Validate/ }));

    expect(screen.getByText("Review Findings")).toBeInTheDocument();
    expect(screen.getByText("DISCLOSURE_COMPLETENESS")).toBeInTheDocument();
    expect(screen.getByText("Security disclosure is missing for secured borrowing Bank Term Loan.")).toBeInTheDocument();
    expect(screen.getByText("Capture security terms in Note 5 before finalising.")).toBeInTheDocument();
  });

  it("shows prior-year and capital movement cues on user data", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.comparative_period = comparativePeriod("PRIOR_ENGAGEMENT");
    state.meta.prior_engagement_id = "prior-1";
    state.validations.review_findings = [
      {
        action: "Ask the preparer to explain capital erosion.",
        category: "ANALYTICAL_REVIEW",
        code: "CAPITAL_EROSION_REVIEW",
        message: "Partner drawings exceed profit.",
        severity: "WARNING",
        source: "note_3",
      },
    ];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: "Sources" }));

    expect(screen.getByText("Comparative figures")).toBeInTheDocument();
    expect(screen.getByText("Prior engagement")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Prepare" }));
    expect(screen.getByText("Capital movement")).toBeInTheDocument();
    expect(screen.getByText("Partner drawings exceed profit.")).toBeInTheDocument();
  });

  it("shows the full source warning and locks saved manual comparatives for processors", async () => {
    const state = sampleState();
    state.entity.comparative_period = comparativePeriod("MANUAL_ENTRY");
    state.source_data.trial_balance[0].closing_balance_py = -900;
    state.source_data.trial_balance[1].closing_balance_py = 900;
    mockStateFetch(state, {
      me: { email: "processor@example.test", firm_name: "Demo Firm", name: "Processor", role: "processor", tenant_id: "tenant-1", user_id: "user-1" },
    });
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    expect(screen.getByText(/Before importing: use the final, reconciled trial balance/i)).toBeInTheDocument();
    expect(screen.getByText(/manual comparative figures are locked after their initial save/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Bank prior-year debit")).toBeDisabled();
  });

  it("lets the assigned preparer submit the confirmed comparative version without displaying its technical id", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.comparative_period = comparativePeriod("EXCEL_IMPORT");
    state.source_data.comparative_source_version = comparativeVersion("PREPARER_CONFIRMED");
    mockStateFetch(state, {
      me: { email: "processor@example.test", firm_name: "Demo Firm", name: "Processor", role: "processor", tenant_id: "tenant-1", user_id: "user-1" },
    });
    const submit = vi.spyOn(EngineApi.prototype, "submitComparativeSourceVersion").mockResolvedValue({});
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    expect(screen.queryByText("comparative-version-internal-id")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Submission note for reviewer"), "Agrees to signed prior statements");
    await user.click(screen.getByRole("button", { name: "Submit comparative set for review" }));

    expect(submit).toHaveBeenCalledWith("comparative-version-internal-id", "Agrees to signed prior statements");
  });

  it("requires a reviewer reason when returning a submitted comparative version", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.entity.comparative_period = comparativePeriod("EXCEL_IMPORT");
    state.source_data.comparative_source_version = comparativeVersion("SUBMITTED");
    mockStateFetch(state, { me: reviewerUser() });
    const returnVersion = vi.spyOn(EngineApi.prototype, "returnComparativeSourceVersion").mockResolvedValue({});
    const approveVersion = vi.spyOn(EngineApi.prototype, "approveComparativeSourceVersion").mockResolvedValue({});
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    const returnButton = screen.getByRole("button", { name: "Return for changes" });
    expect(returnButton).toBeDisabled();
    await user.type(screen.getByLabelText("Reviewer comment"), "Reconcile Note 16 to the face statement");
    expect(returnButton).toBeEnabled();
    await user.click(returnButton);

    expect(returnVersion).toHaveBeenCalledWith("comparative-version-internal-id", "Reconcile Note 16 to the face statement");
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve reviewed figures" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Approve reviewed figures" }));
    expect(approveVersion).toHaveBeenCalledWith("comparative-version-internal-id", "Reconcile Note 16 to the face statement");
  });

  it("saves firm template preferences from settings", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.firm_templates = { footer_signature_block: "For Demo Firm" };
    mockStateFetch(state);
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Settings" }));
    expect(screen.getByRole("heading", { name: "Lexical subscription" })).toBeInTheDocument();
    expect(screen.getByText("Razorpay billing is not configured for this deployment.")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Footer/signature block"));
    await user.type(screen.getByLabelText("Footer/signature block"), "For Updated Firm");
    await user.click(screen.getByRole("button", { name: "Save firm templates" }));

    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "/engine/engagements/engagement-1/state",
        expect.objectContaining({
          body: expect.stringContaining('"footer_signature_block":"For Updated Firm"'),
          method: "PUT",
        }),
      ),
    );
  });

  it("shows classification review points and lets the reviewer respond", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.classification.mappings = [
      {
        balance_nature: "CREDIT",
        classification_source: "TALLY_GROUP",
        closing_balance: "3283669.34",
        confidence: "MEDIUM",
        confirmed: false,
        icai_note: "NOTE_5_LT_BORROWINGS",
        ledger_id: "secured-loans",
        ledger_name: "Secured Loans",
        reason: "Mapped from Tally parent or primary group.",
        requires_review: true,
      },
    ];
    mockStateFetch(state, { me: reviewerUser() });
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: /Mapping/ }));

    expect(screen.getByText("Ledger classifications")).toBeInTheDocument();
    expect(screen.getByText("Secured Loans")).toBeInTheDocument();
    expect(screen.getByText(/32,83,669.34 credit balance inherits its suggestion from the Tally group/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Review response for Secured Loans"), "Security terms confirmed.");
    await user.click(screen.getByRole("button", { name: "Approve mapping" }));

    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "/engine/engagements/engagement-1/classifications/secured-loans/approve",
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });

  it("counts unconfirmed classifications as review points and requires backend ledger ids", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.classification.mappings = [
      {
        balance_nature: "DEBIT",
        classification_source: "KEYWORD",
        closing_balance: "-25000.00",
        confidence: "MEDIUM",
        confirmed: false,
        icai_note: "NOTE_23_EMPLOYEE_BENEFITS",
        ledger_id: null,
        ledger_name: "Salary expense",
        reason: "Mapped from ledger-name keyword fallback; user review is required.",
        requires_review: false,
      },
    ];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });

    const mappingButton = screen.getByRole("button", { name: /Mapping/ });
    expect(mappingButton).toHaveTextContent("1");
    await user.click(mappingButton);
    expect(screen.getByText("Salary expense")).toBeInTheDocument();
    expect(screen.getByText("Missing ledger reference")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save correction" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Approve mapping" })).toBeDisabled();
  });

  it("uses backend endpoints for client setup, team assignment, Zoho import, comments, and approval", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      new Response(JSON.stringify({ ok: true, tenant_id: "tenant/a", user_id: "user/a", entity_id: "entity/a", engagement_id: "eng/a" }), {
        headers: { "Content-Type": "application/json" },
        status: 200,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const api = new EngineApi({
      accessToken: "token",
      apiBaseUrl: "http://backend.test/",
      currentUserId: "user/a",
      engagementId: "eng/a",
      tenantId: "tenant/a",
    });

    await api.createEntity({ constitution: "Proprietorship", name: "Client A" });
    await api.createEngagement({ entity_id: "entity/a", period_start: "2024-04-01", period_end: "2025-03-31" });
    await api.assignEngagement({ processor_id: "processor/a", reviewer_id: "reviewer/a" });
    await api.getZohoAuthorizeUrl();
    await api.addEngagementComment("Please revise Note 11 depreciation.");
    await api.approveEngagement();

    expect(fetchMock).toHaveBeenNthCalledWith(1, "http://backend.test/engine/entities", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "http://backend.test/engine/engagements", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenNthCalledWith(3, "http://backend.test/engine/engagements/eng%2Fa/assign", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenNthCalledWith(
      4,
      "http://backend.test/engine/zoho/oauth/authorize-url",
      expect.objectContaining({ method: "GET" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(5, "http://backend.test/engine/engagements/eng%2Fa/comments", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenNthCalledWith(
      6,
      "http://backend.test/engine/engagements/eng%2Fa/approve",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("uses bearer auth endpoints for sign-in and session restore", async () => {
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.endsWith("/auth/login")
        ? { access_token: "access", csrf_token: "csrf", expires_in: 1800, token_type: "bearer" }
        : { email: "ca@example.test", firm_name: "Firm", name: "CA", role: "firm_admin", tenant_id: "tenant/a", user_id: "user/a" };
      return new Response(JSON.stringify(body), {
        headers: { "Content-Type": "application/json" },
        status: 200,
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const api = new EngineApi({
      accessToken: "",
      apiBaseUrl: "http://backend.test",
      currentUserId: "",
      engagementId: "",
      tenantId: "",
    });

    await api.login("ca@example.test", "correct-password");
    await new EngineApi({ accessToken: "access", apiBaseUrl: "http://backend.test", currentUserId: "", engagementId: "", tenantId: "" }).currentUser();

    expect(fetchMock).toHaveBeenNthCalledWith(1, "http://backend.test/auth/login", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://backend.test/auth/me",
      expect.objectContaining({ headers: expect.objectContaining({ Authorization: "Bearer access" }) }),
    );
  });

  it("refreshes an expired access token once and retries the failed request", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid or expired token." }), {
          headers: { "Content-Type": "application/json" },
          status: 401,
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ access_token: "access-2", csrf_token: "csrf-2", expires_in: 1800, token_type: "bearer" }), {
          headers: { "Content-Type": "application/json" },
          status: 200,
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ email: "ca@example.test", firm_name: "Firm", name: "CA", role: "firm_admin", tenant_id: "tenant/a", user_id: "user/a" }), {
          headers: { "Content-Type": "application/json" },
          status: 200,
        }),
      );
    const onTokensRefreshed = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    await new EngineApi({
      accessToken: "expired",
      apiBaseUrl: "http://backend.test",
      csrfToken: "csrf-1",
      currentUserId: "",
      engagementId: "",
      onTokensRefreshed,
      tenantId: "",
    }).currentUser();

    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://backend.test/auth/refresh",
      expect.objectContaining({ body: JSON.stringify({}), credentials: "include", headers: expect.objectContaining({ "X-CSRF-Token": "csrf-1" }), method: "POST" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "http://backend.test/auth/me",
      expect.objectContaining({ headers: expect.objectContaining({ Authorization: "Bearer access-2" }) }),
    );
    expect(onTokensRefreshed).toHaveBeenCalledWith(expect.objectContaining({ access_token: "access-2", csrf_token: "csrf-2" }));
  });

  it("signs out and clears engagement state from the UI", async () => {
    const user = userEvent.setup();
    document.cookie = "nce.csrf_token=csrf; path=/";
    mockStateFetch(sampleState(), {
      me: { email: "admin@example.test", firm_name: "Demo Firm", name: "Admin", role: "firm_admin", tenant_id: "tenant-1", user_id: "user-1" },
    });
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(localStorage.getItem("nce.accessToken")).toBeNull();
    expect(localStorage.getItem("nce.refreshToken")).toBeNull();
    expect(fetch).toHaveBeenCalledWith(
      "/auth/logout",
      expect.objectContaining({ body: JSON.stringify({}), credentials: "include", headers: expect.objectContaining({ "X-CSRF-Token": "csrf" }), method: "POST" }),
    );
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });

  it("requires an exact-period declaration before replacing imported source data", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    mockStateFetch(state);
    vi.spyOn(EngineApi.prototype, "analyzeSource").mockResolvedValue(sourceAnalysisResponse());
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("radio", { name: /^Tally/ }));
    await user.upload(screen.getByLabelText(/Select trial balance XML/i), new File(["<xml />"], "replacement.xml", { type: "text/xml" }));
    await user.click(screen.getByRole("checkbox", { name: /intended accounting export/i }));
    await user.click(screen.getByRole("button", { name: "Analyse without retaining file" }));

    const confirm = await screen.findByRole("button", { name: "Confirm and import source" });
    expect(confirm).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I confirm this is the intended final trial balance/i }));
    expect(confirm).toBeEnabled();
  });

  it("opens the exact field supplied by a validation remediation target", async () => {
    const user = userEvent.setup();
    const state = sampleState();
    state.validations.hard_blockers = [{
      code: "NOTE_1_ACTIVITY_REQUIRED",
      message: "Note 1 address is required.",
      remediation: {
        field_key: "address",
        focus: "manual_field",
        label: "Open Note 1 address",
        note_key: "note_1",
        surface: "PREPARATION",
      },
      severity: "ERROR",
    }];
    mockStateFetch(state);
    render(<App />);

    await screen.findByRole("heading", { name: "Sources" });
    await user.click(screen.getByRole("button", { name: /Validate/ }));
    await user.click(screen.getByRole("button", { name: "Open Note 1 address" }));

    expect(await screen.findByRole("heading", { name: "Preparation" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Address")).toHaveFocus());
  });

  it("preserves the current page on reload during a logged in session without duplicate token refreshes", async () => {
    window.history.pushState(null, "", "/clients");
    mockStateFetch(sampleState());
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Clients" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/clients");
    const refreshCalls = vi.mocked(fetch).mock.calls.filter(([url]) => String(url).endsWith("/auth/refresh"));
    expect(refreshCalls).toHaveLength(1);
  });
});

function mockStateFetch(state: EngagementState, options: { additionalState?: EngagementState; me?: Record<string, unknown> } = {}) {
  const currentUser = options.me ?? { email: "admin@example.test", firm_name: "Demo Firm", name: "Admin", role: "firm_admin", tenant_id: "tenant-1", user_id: "user-1" };
  const states = [state, ...(options.additionalState ? [options.additionalState] : [])];
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.endsWith("/health")
        ? { schema_id: "test", service: "engine", status: "ok" }
        : url.endsWith("/auth/refresh")
          ? { access_token: "access", csrf_token: "csrf", expires_in: 1800, token_type: "bearer" }
        : url.endsWith("/auth/me")
          ? currentUser
        : url.endsWith("/billing/status")
          ? {
              can_purchase: currentUser.role === "firm_admin",
              enabled: false,
              plans: [],
              subscription_ends_at: null,
              subscription_status: "TRIAL",
            }
        : url.endsWith("/engine/entities?include_archived=true")
          ? states.map((item, index) => ({
              address: `${index + 1} Market Road`,
              constitution: item.entity.constitution,
              entity_id: item.meta.entity_id,
              is_active: true,
              name: item.entity.name,
              nature_of_business: "Professional services",
              pan: "ABCDE1234F",
              tenant_id: item.meta.tenant_id,
            }))
        : url.includes("/users?include_inactive=true")
          ? [{ ...currentUser, is_active: true }]
        : url.endsWith("/workflow")
          ? []
        : url.endsWith("/engine/engagements?include_archived=true")
          ? states.map((item) => ({
              assigned_processor_id: item.meta.assigned_processor_id,
              assigned_processor_name: "Patel Processor",
              assigned_reviewer_id: item.meta.assigned_reviewer_id,
              assigned_reviewer_name: "Rao Reviewer",
              constitution: item.entity.constitution,
              created_by: "user-1",
              engagement_id: item.meta.engagement_id,
              entity_id: item.meta.entity_id,
              entity_name: item.entity.name,
              is_active: true,
              period_end: "2025-03-31",
              period_start: "2024-04-01",
              status: item.meta.status,
              tenant_id: item.meta.tenant_id,
            }))
          : states.find((item) => url.includes(`/engine/engagements/${item.meta.engagement_id}/`)) ?? state;
      return new Response(JSON.stringify(body), {
        headers: { "Content-Type": "application/json" },
        status: 200,
      });
    }),
  );
  seedWorkspace();
}

function reviewerUser() {
  return { email: "reviewer@example.test", firm_name: "Demo Firm", name: "Rao Reviewer", role: "reviewer", tenant_id: "tenant-1", user_id: "reviewer-1" };
}

function seedWorkspace() {
  document.cookie = "nce.csrf_token=csrf; path=/";
  localStorage.setItem(
    "nce.firm",
    JSON.stringify({ adminEmail: "admin@example.test", adminName: "Admin", firmName: "Demo Firm", tenantId: "tenant-1", userId: "user-1" }),
  );
  localStorage.setItem("nce.selectedEngagementId", "engagement-1");
}

function stateWithoutSourceData(): EngagementState {
  const state = JSON.parse(JSON.stringify(sampleState())) as EngagementState;
  state.source_data.import_log = [];
  state.source_data.trial_balance = [];
  state.source_data.trial_balance_summary = {
    credit_total_cy: 0,
    debit_total_cy: 0,
    difference_cy: 0,
    is_tallied: false,
    ledger_count: 0,
    normalized_revision_sha256: null,
    source_channel: null,
  };
  state.validations.import_issues = [];
  state.validations.warnings = [];
  state.validations.hard_blockers = [];
  state.export.ready_for_draft = false;
  state.export.ready_for_final = false;
  return state;
}

function sourceAnalysisResponse(overrides: Partial<SourceAnalysisResponse["analysis"]> = {}): SourceAnalysisResponse {
  return {
    analysis_token: "signed-analysis-token",
    analysis: {
      currency: "INR",
      entity: { match_status: "MATCH", name: "Demo Entity" },
      expected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" },
      expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
      available_targets: [],
      facts: [],
      ignored_period_labels: [],
      issues: [],
      ledgers: [
        { closing_balance: "-1000", ledger_name: "Bank", row_id: "row-bank" },
        { closing_balance: "1000", ledger_name: "Capital", row_id: "row-capital" },
      ],
      sheets: [],
      purpose: "CURRENT_TRIAL_BALANCE",
      raw_file_retained: false,
      selected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" },
      source_format: "TALLY_XML",
      tb_summary: { credit_total: "1000", debit_total: "1000", difference: "0", is_tallied: true, ledger_count: 2 },
      unmapped_lines: [],
      unit: "RUPEES",
      ...overrides,
    },
  };
}

function comparativeVersion(status: "PREPARER_CONFIRMED" | "SUBMITTED") {
  return {
    completeness: { is_complete: true, missing_targets: [] },
    currency: "INR",
    edits: [],
    expected_period: { end: "2025-03-31", start: "2024-04-01" },
    facts: [],
    normalized_revision_sha256: "a".repeat(64),
    period_end: "2025-03-31",
    period_start: "2024-04-01",
    prepared_at: "2026-08-10T10:00:00Z",
    prepared_by: "user-1",
    presentation_unit: "FULL_RUPEES",
    raw_file_retained: false as const,
    review_items: [{ accepted_amount: "1000", action: "ACCEPTED" as const, edited: false, excluded: false, fact_id: "fact-1", proposed_amount: null, reason: null, target_code: "BS_TOTAL_ASSETS", target_label: "Total assets" }],
    exceptions: [],
    review_comment: null,
    reviewed_at: null,
    reviewed_by: null,
    selected_period: { end: "2025-03-31", start: "2024-04-01" },
    source_format: "XLSX",
    status,
    version_id: "comparative-version-internal-id",
    version_number: 1,
    validations: [],
  };
}

function comparativePeriod(source: string) {
  return { end: "2025-03-31", source, start: "2024-04-01" };
}

function sampleState(): EngagementState {
  return {
    applicability: { note_1: true, note_2: true, note_17: true },
    classification: { mappings: [], unclassified_balance: 0 },
    entity: {
      constitution: "Proprietorship",
      name: "Demo Entity",
      preparation_profile: { complete: true, required_questions: [] },
      rounding_basis: "RUPEES",
    },
    export: {
      exports: [],
      final_blockers: [],
      ready_for_draft: true,
      ready_for_final: true,
      reporting_framework_id: "NCE_ICAI_GN",
      supported_formats: ["XLSX", "PDF"],
      version_summary: {
        canonical_state_changed_since_latest_export: false,
        latest_export: null,
        source_package_changed_since_latest_export: false,
      },
    },
    firm_templates: {},
    meta: {
      assigned_processor_id: "user-1",
      assigned_reviewer_id: "reviewer-1",
      engagement_id: "engagement-1",
      entity_id: "entity-1",
      status: "IN_REVIEW",
      tenant_id: "tenant-1",
    },
    note_review: {
      note_1: { note_number: 1, status: "SUBMITTED", title: "Entity information" },
      note_2: { note_number: 2, status: "SUBMITTED", title: "Accounting policies" },
      note_17: { note_number: 17, status: "SUBMITTED", title: "Cash and cash equivalents" },
      note_27: { note_number: 27, status: "DRAFT", title: "Contingent liabilities" },
    },
    notes: {
      note_1: { legal_name: "Demo Entity", missing_manual_fields: ["address"] },
      note_2: { basis_of_preparation: "", missing_manual_fields: ["revenue_recognition_policy"] },
      note_17: { rows: [{ amount_cy: 1000, description: "Bank balance" }], total_cy: 1000 },
      note_27: {},
    },
    source_data: {
      import_log: [{ format: "TALLY_XML", normalized_revision_sha256: "abc", raw_file_retained: false }],
      stock_summary: [],
      trade_payables_billwise: [],
      trade_receivables_billwise: [],
      trial_balance: [
        { closing_balance_cy: -1000, ledger_id: "bank", ledger_name: "Bank", opening_balance_cy: 0, tally_parent_group: "Bank Accounts" },
        { closing_balance_cy: 1000, ledger_id: "capital", ledger_name: "Capital", opening_balance_cy: 0, tally_parent_group: "Capital Account" },
      ],
      trial_balance_summary: {
        credit_total_cy: 1000,
        debit_total_cy: 1000,
        difference_cy: 0,
        is_tallied: true,
        ledger_count: 2,
        normalized_revision_sha256: "abc",
        source_channel: "TALLY_XML",
      },
    },
    statements: {
      balance_sheet: {
        balance_difference_cy: 0,
        current_assets_total_cy: 1000,
        current_liabilities_total_cy: 0,
        non_current_assets_total_cy: 0,
        non_current_liabilities_total_cy: 0,
        owners_funds_total_cy: 1000,
        total_assets_cy: 1000,
        total_liabilities_cy: 1000,
      },
      cash_flow: {
        financing_activities: 0,
        investing_activities: 0,
        net_change_in_cash: 0,
        operating_activities: 0,
      },
      profit_and_loss: {
        profit_before_tax_cy: 0,
        profit_loss_for_year_cy: 0,
        total_expenses_cy: 0,
        total_income_cy: 0,
      },
    },
    validations: {
      checks: [{ code: "TRIAL_BALANCE_TALLIED", status: "PASS" }],
      hard_blockers: [],
      import_issues: [],
      override_policy: { allowed_codes: [], non_overridable_categories: [], reason_required: true },
      review_findings: [],
      warnings: [],
    },
  };
}
