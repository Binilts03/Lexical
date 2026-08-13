import { render, screen } from "@testing-library/react";
import "../test/setup";
import { AuthPage } from "./AuthPage";
import { emptyFirm } from "../workflow/model";

describe("AuthPage accessibility", () => {
  it("uses native account-field semantics on login", () => {
    renderPage("login");

    expect(screen.getByLabelText("Email")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Email")).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  });

  it("keeps account signup independent from clients and engagements", () => {
    renderPage("signup", {
      firm: { ...emptyFirm, adminEmail: "admin@example.com", adminName: "Admin", adminPassword: "long-password", firmName: "Example Firm" },
    });

    expect(screen.getByLabelText("Admin Email")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Admin Password")).toHaveAttribute("autocomplete", "new-password");
    expect(screen.getByRole("button", { name: "Create account" })).toBeEnabled();
    expect(screen.queryByLabelText("Client Name")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Financial year")).not.toBeInTheDocument();
    expect(screen.queryByText(/review assignment/i)).not.toBeInTheDocument();
  });
});

function renderPage(
  mode: "login" | "signup",
  overrides: Partial<Parameters<typeof AuthPage>[0]> = {},
) {
  const props: Parameters<typeof AuthPage>[0] = {
    authForm: { email: "", password: "" },
    busy: false,
    error: null,
    firm: emptyFirm,
    mode,
    onOpenLogin: vi.fn(),
    onOpenSignup: vi.fn(),
    onSignIn: vi.fn(),
    onSignUp: vi.fn(),
    setAuthForm: vi.fn(),
    setFirm: vi.fn(),
    ...overrides,
  };
  return render(<AuthPage {...props} />);
}
