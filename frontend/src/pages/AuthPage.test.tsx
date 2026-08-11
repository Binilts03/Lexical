import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "../test/setup";
import { AuthPage } from "./AuthPage";
import { defaultClientForm, defaultTeamForm, emptyFirm } from "../workflow/model";

describe("AuthPage accessibility", () => {
  it("uses native account-field semantics on login", () => {
    renderPage("login");

    expect(screen.getByLabelText("Email")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Email")).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  });

  it("announces signup progress and advances it with the visible steps", async () => {
    const user = userEvent.setup();
    renderPage("signup", {
      firm: { ...emptyFirm, adminEmail: "admin@example.com", adminName: "Admin", adminPassword: "long-password", firmName: "Example Firm" },
      clientForm: { ...defaultClientForm, clientName: "Example Client" },
    });

    expect(screen.getByRole("status")).toHaveTextContent("Step 1 of 3 · Firm account");
    expect(screen.getByLabelText("Admin Email")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Admin Password")).toHaveAttribute("autocomplete", "new-password");

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("status")).toHaveTextContent("Step 2 of 3 · First engagement");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("status")).toHaveTextContent("Step 3 of 3 · Review assignment");
  });
});

function renderPage(
  mode: "login" | "signup",
  overrides: Partial<Parameters<typeof AuthPage>[0]> = {},
) {
  const props: Parameters<typeof AuthPage>[0] = {
    authForm: { email: "", password: "" },
    busy: false,
    clientForm: defaultClientForm,
    error: null,
    firm: emptyFirm,
    mode,
    onCreateClient: vi.fn(),
    onOpenLogin: vi.fn(),
    onOpenSignup: vi.fn(),
    onSignIn: vi.fn(),
    setAuthForm: vi.fn(),
    setClientForm: vi.fn(),
    setFirm: vi.fn(),
    setTeamForm: vi.fn(),
    teamForm: defaultTeamForm,
    ...overrides,
  };
  return render(<AuthPage {...props} />);
}
