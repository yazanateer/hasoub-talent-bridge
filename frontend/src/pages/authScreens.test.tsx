import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as authApi from "@/lib/auth/authApi";
import { SESSION_EXPIRED_KEY } from "@/lib/auth/refresh";
import { clearSession } from "@/lib/auth/sessionStore";
import { forgetVerification } from "@/lib/auth/verification";
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { ResetPasswordPage } from "@/pages/ResetPasswordPage";
import { SignInPage } from "@/pages/SignInPage";
import { VerifyEmailPage } from "@/pages/VerifyEmailPage";
import { apiError, networkError } from "@/test/authTestUtils";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  register: vi.fn(),
  verifyEmail: vi.fn(),
  resendVerification: vi.fn(),
  requestPasswordReset: vi.fn(),
  confirmPasswordReset: vi.fn(),
  login: vi.fn(),
}));
const api = vi.mocked(authApi);

const GOOD_PASSWORD = "correct-horse-battery";

beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(async () => {
  clearSession();
  window.sessionStorage.clear();
  await act(() => i18n.changeLanguage("en"));
});

function type(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

const account = {
  id: "a",
  email: "sara@example.org",
  role: "Candidate" as const,
  account_state: "Unverified" as const,
  created_at: "2026-11-01T00:00:00Z",
};

describe("RegisterPage (requirement 1)", () => {
  function fill(email = "sara@example.org", password = GOOD_PASSWORD) {
    renderWithProviders(<RegisterPage />, "/register");
    fireEvent.click(screen.getByLabelText(/^Candidate/));
    type("Email address", email);
    type("Password", password);
  }

  it("offers Candidate and Referrer only", () => {
    renderWithProviders(<RegisterPage />, "/register");
    const radios = screen.getAllByRole("radio");
    expect(radios.map((r) => (r as HTMLInputElement).value)).toEqual([
      "Candidate",
      "Referrer",
    ]);
  });

  it("registers, shows pending, then the confirmation with the address", async () => {
    const pending = deferred<typeof account>();
    api.register.mockReturnValue(pending.promise);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByRole("button", { name: "Creating account…" }),
    ).toBeDisabled();
    expect(api.register).toHaveBeenCalledWith({
      email: "sara@example.org",
      password: GOOD_PASSWORD,
      role: "Candidate",
    });
    pending.resolve(account);
    expect(
      await screen.findByTestId("register-confirmation"),
    ).toHaveTextContent("sara@example.org");
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });

  it("rejects an invalid email without sending and keeps the values", async () => {
    fill("not-an-email");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText(/Enter a valid email address/),
    ).toBeInTheDocument();
    expect(api.register).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Email address")).toHaveValue("not-an-email");
    expect(screen.getByLabelText("Password")).toHaveValue(GOOD_PASSWORD);
  });

  it("rejects an email over 254 characters", async () => {
    fill(`${"a".repeat(250)}@example.org`);
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText(/at most 254 characters/),
    ).toBeInTheDocument();
    expect(api.register).not.toHaveBeenCalled();
  });

  it("names each unmet password rule and sends nothing", async () => {
    fill("sara@example.org", "   ");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText("Enter a password that is not only spaces."),
    ).toBeInTheDocument();
    expect(screen.getByText("Use at least 12 characters.")).toBeInTheDocument();
    expect(api.register).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Email address")).toHaveValue(
      "sara@example.org",
    );
  });

  it("explains an already-registered email and clears only the password", async () => {
    api.register.mockRejectedValue(apiError(409, "conflict"));
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText(/This email address cannot be used/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Email address")).toHaveValue(
      "sara@example.org",
    );
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(screen.getByLabelText(/^Candidate/)).toBeChecked();
    expect(
      screen.getByRole("button", { name: "Create account" }),
    ).toBeEnabled();
  });

  it("shows a retryable form error on a network failure", async () => {
    api.register.mockRejectedValueOnce(networkError());
    api.register.mockResolvedValueOnce(account);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong",
    );
    expect(screen.getByLabelText("Email address")).toHaveValue(
      "sara@example.org",
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByTestId("register-confirmation"),
    ).toBeInTheDocument();
    expect(api.register).toHaveBeenCalledTimes(2);
  });

  it("resends once per activation with a neutral acknowledgement", async () => {
    api.register.mockResolvedValue(account);
    const resend = deferred<void>();
    api.resendVerification.mockReturnValue(resend.promise);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    const button = await screen.findByRole("button", {
      name: "Resend verification email",
    });
    fireEvent.click(button);
    const sending = await screen.findByRole("button", { name: "Sending…" });
    expect(sending).toBeDisabled();
    fireEvent.click(sending);
    expect(api.resendVerification).toHaveBeenCalledTimes(1);
    expect(api.resendVerification).toHaveBeenCalledWith("sara@example.org");
    resend.resolve();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "If this address belongs to an unverified account",
    );
  });
});

describe("VerifyEmailPage (requirement 2)", () => {
  afterEach(() => {
    forgetVerification("tok-1");
  });

  it("verifies once under StrictMode and shows success with a sign-in link", async () => {
    api.verifyEmail.mockResolvedValue({ ...account, account_state: "Active" });
    renderWithProviders(
      <StrictMode>
        <VerifyEmailPage />
      </StrictMode>,
      "/verify-email?token=tok-1",
    );
    expect(screen.getByTestId("verify-pending")).toHaveAttribute(
      "role",
      "status",
    );
    expect(await screen.findByTestId("verify-success")).toBeInTheDocument();
    expect(api.verifyEmail).toHaveBeenCalledTimes(1);
    expect(api.verifyEmail).toHaveBeenCalledWith("tok-1");
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });

  it("explains an invalid token and offers a new link", async () => {
    api.verifyEmail.mockRejectedValue(apiError(400, "invalid_token"));
    api.resendVerification.mockResolvedValue();
    renderWithProviders(<VerifyEmailPage />, "/verify-email?token=tok-1");
    expect(await screen.findByTestId("verify-invalid")).toHaveTextContent(
      "cannot be used",
    );
    type("Email address", "sara@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Send a new link" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "If this address belongs to an unverified account",
    );
    expect(api.resendVerification).toHaveBeenCalledWith("sara@example.org");
  });

  it("treats an empty token as invalid and sends nothing", async () => {
    renderWithProviders(<VerifyEmailPage />, "/verify-email?token=");
    expect(await screen.findByTestId("verify-invalid")).toBeInTheDocument();
    expect(api.verifyEmail).not.toHaveBeenCalled();
  });

  it("validates the resend form before sending", async () => {
    renderWithProviders(<VerifyEmailPage />, "/verify-email");
    fireEvent.click(screen.getByRole("button", { name: "Send a new link" }));
    expect(
      await screen.findByText("Enter your email address."),
    ).toBeInTheDocument();
    expect(api.resendVerification).not.toHaveBeenCalled();
  });

  it("offers a retry with the same token when unreachable", async () => {
    api.verifyEmail.mockRejectedValueOnce(networkError());
    api.verifyEmail.mockResolvedValueOnce({
      ...account,
      account_state: "Active",
    });
    renderWithProviders(<VerifyEmailPage />, "/verify-email?token=tok-1");
    expect(await screen.findByTestId("verify-unavailable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("verify-success")).toBeInTheDocument();
    expect(api.verifyEmail).toHaveBeenNthCalledWith(2, "tok-1");
  });
});

describe("ForgotPasswordPage (requirements 3.1-3.4)", () => {
  it("shows the same acknowledgement after a valid request", async () => {
    api.requestPasswordReset.mockResolvedValue();
    renderWithProviders(<ForgotPasswordPage />, "/forgot-password");
    type("Email address", "anyone@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByTestId("forgot-done")).toHaveTextContent(
      "If an account exists for this address",
    );
    expect(api.requestPasswordReset).toHaveBeenCalledWith("anyone@example.org");
  });

  it("rejects a malformed email without sending", async () => {
    renderWithProviders(<ForgotPasswordPage />, "/forgot-password");
    type("Email address", "nope");
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(
      await screen.findByText(/Enter a valid email address/),
    ).toBeInTheDocument();
    expect(api.requestPasswordReset).not.toHaveBeenCalled();
  });

  it("keeps the email and shows a retryable error when unreachable", async () => {
    api.requestPasswordReset.mockRejectedValue(networkError());
    renderWithProviders(<ForgotPasswordPage />, "/forgot-password");
    type("Email address", "anyone@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong",
    );
    expect(screen.queryByTestId("forgot-done")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Email address")).toHaveValue(
      "anyone@example.org",
    );
  });
});

describe("ResetPasswordPage (requirements 3.5-3.12)", () => {
  function open(token = "reset-1") {
    renderWithProviders(
      <ResetPasswordPage />,
      `/reset-password?token=${token}`,
    );
  }

  it("shows the form and sends nothing on load", () => {
    open();
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
    expect(screen.getByLabelText("Confirm new password")).toBeInTheDocument();
    expect(api.confirmPasswordReset).not.toHaveBeenCalled();
  });

  it("reports a mismatch without sending", async () => {
    open();
    type("New password", GOOD_PASSWORD);
    type("Confirm new password", `${GOOD_PASSWORD}x`);
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(
      await screen.findByText("The two passwords do not match."),
    ).toBeInTheDocument();
    expect(api.confirmPasswordReset).not.toHaveBeenCalled();
  });

  it("reports an unmet rule without sending", async () => {
    open();
    type("New password", "short");
    type("Confirm new password", "short");
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(
      await screen.findByText("Use at least 12 characters."),
    ).toBeInTheDocument();
    expect(api.confirmPasswordReset).not.toHaveBeenCalled();
  });

  it("saves, shows progress, then success with no password kept", async () => {
    const pending = deferred<void>();
    api.confirmPasswordReset.mockReturnValue(pending.promise);
    open();
    type("New password", GOOD_PASSWORD);
    type("Confirm new password", GOOD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(
      await screen.findByRole("button", { name: "Saving…" }),
    ).toBeDisabled();
    pending.resolve();
    expect(await screen.findByTestId("reset-success")).toBeInTheDocument();
    expect(api.confirmPasswordReset).toHaveBeenCalledWith(
      "reset-1",
      GOOD_PASSWORD,
    );
    expect(document.querySelector("input[type=password]")).toBeNull();
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });

  it("explains a rejected token and links to a new request", async () => {
    api.confirmPasswordReset.mockRejectedValue(apiError(400, "invalid_token"));
    open();
    type("New password", GOOD_PASSWORD);
    type("Confirm new password", GOOD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(await screen.findByTestId("reset-invalid")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Request a new reset link" }),
    ).toHaveAttribute("href", "/forgot-password");
  });

  it("treats a missing token as invalid without a request", () => {
    renderWithProviders(<ResetPasswordPage />, "/reset-password");
    expect(screen.getByTestId("reset-invalid")).toBeInTheDocument();
    expect(api.confirmPasswordReset).not.toHaveBeenCalled();
  });

  it("keeps the form for a retry with the same token when unreachable", async () => {
    api.confirmPasswordReset.mockRejectedValueOnce(networkError());
    api.confirmPasswordReset.mockResolvedValueOnce();
    open();
    type("New password", GOOD_PASSWORD);
    type("Confirm new password", GOOD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    expect(await screen.findByTestId("reset-success")).toBeInTheDocument();
    expect(api.confirmPasswordReset).toHaveBeenNthCalledWith(
      2,
      "reset-1",
      GOOD_PASSWORD,
    );
  });
});

describe("SignInPage additions (requirements 2.8, 4.4)", () => {
  it("offers to resend verification for an unverified account", async () => {
    api.login.mockRejectedValue(apiError(403, "verification_required"));
    api.resendVerification.mockResolvedValue();
    renderWithProviders(<SignInPage />, "/sign-in");
    type("Email", "new@example.org");
    type("Password", "whatever-123");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Resend verification email" }),
    );
    await waitFor(() =>
      expect(api.resendVerification).toHaveBeenCalledWith("new@example.org"),
    );
  });

  it("shows the session-expired notice once", () => {
    window.sessionStorage.setItem(SESSION_EXPIRED_KEY, "1");
    renderWithProviders(<SignInPage />, "/sign-in");
    expect(screen.getByTestId("session-expired")).toHaveTextContent(
      "Your session expired",
    );
    expect(window.sessionStorage.getItem(SESSION_EXPIRED_KEY)).toBeNull();
  });

  it("links to registration and password reset", () => {
    renderWithProviders(<SignInPage />, "/sign-in");
    expect(
      screen.getByRole("link", { name: "Create an account" }),
    ).toHaveAttribute("href", "/register");
    expect(
      screen.getByRole("link", { name: "Forgot your password?" }),
    ).toHaveAttribute("href", "/forgot-password");
  });
});
