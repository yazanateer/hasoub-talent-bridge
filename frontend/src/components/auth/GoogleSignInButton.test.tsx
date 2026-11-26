import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import i18n from "@/i18n";
import { RegisterPage } from "@/pages/RegisterPage";
import { SignInPage } from "@/pages/SignInPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const google = vi.hoisted(() => ({
  options: vi.fn(),
  start: vi.fn(),
  leave: vi.fn(),
}));

vi.mock("@/lib/auth/googleApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleApi")>()),
  fetchAuthOptions: () => google.options(),
  startGoogle: (input: unknown) => google.start(input),
}));

vi.mock("@/lib/auth/googleFlow", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleFlow")>()),
  leaveFor: (url: string) => google.leave(url),
}));

function unavailable(): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError("failed", "503", config, null, {
    status: 503,
    statusText: "",
    headers: {},
    config,
    data: { error: { code: "google_unavailable", message: "x" } },
  });
}

beforeEach(() => {
  google.options.mockResolvedValue({ google: true });
  google.start.mockResolvedValue({
    authorization_url: "https://accounts.example/auth?x=1",
  });
});

afterEach(async () => {
  vi.clearAllMocks();
  window.sessionStorage.clear();
  await act(() => i18n.changeLanguage("en"));
});

describe("Google button on the sign-in page (google-sign-in 1.1, 1.5)", () => {
  it("is shown above the email form when Google is on", async () => {
    renderWithProviders(<SignInPage />, "/sign-in");

    const button = await screen.findByRole("button", {
      name: "Sign in with Google",
    });
    const email = screen.getByLabelText("Email");
    expect(
      button.compareDocumentPosition(email) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.getByText("or")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("is not shown when Google is off, and the form still works", async () => {
    google.options.mockResolvedValue({ google: false });
    renderWithProviders(<SignInPage />, "/sign-in");

    await waitFor(() => expect(google.options).toHaveBeenCalled());
    expect(
      screen.queryByRole("button", { name: "Sign in with Google" }),
    ).toBeNull();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
  });

  it("starts a sign-in, remembers the page and leaves for Google", async () => {
    renderWithProviders(<SignInPage />, "/sign-in");

    fireEvent.click(
      await screen.findByRole("button", { name: "Sign in with Google" }),
    );

    await waitFor(() =>
      expect(google.leave).toHaveBeenCalledWith(
        "https://accounts.example/auth?x=1",
      ),
    );
    expect(google.start).toHaveBeenCalledWith({ intent: "sign_in" });
    expect(window.sessionStorage.getItem("htb.googleFrom")).toBe("/sign-in");
  });
});

describe("Google button on the sign-up page (google-sign-in 1.2, 3.1)", () => {
  it("asks for the Role first when none is chosen", async () => {
    renderWithProviders(<RegisterPage />, "/register");

    fireEvent.click(
      await screen.findByRole("button", { name: "Sign up with Google" }),
    );

    expect(
      await screen.findByText("Choose how you are joining."),
    ).toBeInTheDocument();
    expect(google.start).not.toHaveBeenCalled();
  });

  it("starts a sign-up with the chosen Role", async () => {
    renderWithProviders(<RegisterPage />, "/register");

    fireEvent.click(screen.getByRole("radio", { name: /Referrer/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Sign up with Google" }),
    );

    await waitFor(() => expect(google.leave).toHaveBeenCalled());
    expect(google.start).toHaveBeenCalledWith({
      intent: "sign_up",
      role: "Referrer",
    });
  });
});

describe("the button itself (google-sign-in 1.6, 1.7, 7.2, 8.2)", () => {
  it("is a keyboard-operable button with the G mark as decoration", async () => {
    renderWithProviders(<GoogleSignInButton intent="sign_in" />);

    const button = screen.getByRole("button", { name: "Sign in with Google" });
    expect(button).toHaveAttribute("type", "button");
    expect(button.querySelector("img")).toHaveAttribute("alt", "");
    button.focus();
    expect(button).toHaveFocus();
  });

  it("shows the pending label and ignores a second press", async () => {
    let resolve!: (value: { authorization_url: string }) => void;
    google.start.mockReturnValue(new Promise((done) => (resolve = done)));
    renderWithProviders(<GoogleSignInButton intent="sign_in" />);

    const button = screen.getByRole("button", { name: "Sign in with Google" });
    fireEvent.click(button);
    fireEvent.click(button);

    expect(
      await screen.findByRole("button", { name: "Opening Google…" }),
    ).toBeDisabled();
    resolve({ authorization_url: "https://accounts.example/auth" });
    await waitFor(() => expect(google.leave).toHaveBeenCalledTimes(1));
    expect(google.start).toHaveBeenCalledTimes(1);
  });

  it("explains in plain words when Google is down", async () => {
    google.start.mockRejectedValue(unavailable());
    renderWithProviders(<GoogleSignInButton intent="sign_in" />);

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in with Google" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Google is not answering right now.",
    );
    expect(google.leave).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Sign in with Google" }),
    ).toBeEnabled();
  });

  it.each([
    ["ar", "تسجيل الدخول عبر Google"],
    ["he", "כניסה עם Google"],
  ])(
    "is labelled in %s inside a right-to-left page",
    async (language, name) => {
      await act(() => i18n.changeLanguage(language));
      renderWithProviders(
        <div dir="rtl">
          <GoogleSignInButton intent="sign_in" />
        </div>,
      );

      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    },
  );
});
