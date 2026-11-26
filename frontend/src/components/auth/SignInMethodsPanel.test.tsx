import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SignInMethodsPanel } from "@/components/auth/SignInMethodsPanel";
import i18n from "@/i18n";
import type { SignInMethods } from "@/lib/auth/googleApi";
import { renderWithProviders } from "@/test/renderWithProviders";

const api = vi.hoisted(() => ({
  methods: vi.fn<() => Promise<SignInMethods>>(),
  options: vi.fn(),
  unlink: vi.fn<() => Promise<void>>(),
}));

vi.mock("@/lib/auth/googleApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleApi")>()),
  fetchSignInMethods: () => api.methods(),
  fetchAuthOptions: () => api.options(),
  unlinkGoogle: () => api.unlink(),
}));

/** Renders the current router state, so a test can see it being cleared. */
function StateProbe() {
  const state: unknown = useLocation().state;
  return <span data-testid="router-state">{JSON.stringify(state)}</span>;
}

function open(state: unknown = null) {
  return renderWithProviders(
    <Routes>
      <Route
        path="/account"
        element={
          <>
            <SignInMethodsPanel />
            <StateProbe />
          </>
        }
      />
    </Routes>,
    { pathname: "/account", state },
  );
}

beforeEach(() => {
  api.options.mockResolvedValue({ google: true });
  api.unlink.mockResolvedValue(undefined);
});

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("SignInMethodsPanel (google-sign-in 4.3 to 4.5)", () => {
  it("shows a Google-only Account and keeps it from locking itself out", async () => {
    api.methods.mockResolvedValue({ email: false, google: true });
    open();

    expect(await screen.findByTestId("method-password")).toHaveTextContent(
      "Not set",
    );
    expect(screen.getByTestId("method-google")).toHaveTextContent("Linked");
    const remove = screen.getByRole("button", { name: "Remove Google" });
    expect(remove).toBeDisabled();
    expect(remove).toHaveAccessibleDescription(/first set a password/);
    expect(screen.queryByRole("button", { name: "Link Google" })).toBeNull();
  });

  it("removes Google while a password remains and says so", async () => {
    api.methods
      .mockResolvedValueOnce({ email: true, google: true })
      .mockResolvedValue({ email: true, google: false });
    open();

    fireEvent.click(
      await screen.findByRole("button", { name: "Remove Google" }),
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Google sign-in was removed from your account.",
    );
    expect(api.unlink).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.getByTestId("method-google")).toHaveTextContent(
        "Not linked",
      ),
    );
    expect(
      screen.getByRole("button", { name: "Link Google" }),
    ).toBeInTheDocument();
  });

  it("offers to link Google only while Google sign-in is on", async () => {
    api.methods.mockResolvedValue({ email: true, google: false });
    api.options.mockResolvedValue({ google: false });
    open();

    expect(await screen.findByTestId("method-google")).toHaveTextContent(
      "Not linked",
    );
    await waitFor(() => expect(api.options).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Link Google" })).toBeNull();
  });

  it("shows the link confirmation once and clears it from the history", async () => {
    api.methods.mockResolvedValue({ email: true, google: true });
    open({ googleNotice: "auth.google.methods.linkedDone" });

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Google sign-in was added to your account.",
    );
    await waitFor(() =>
      expect(screen.getByTestId("router-state")).toHaveTextContent("null"),
    );
  });

  it("is labelled in Hebrew", async () => {
    await act(() => i18n.changeLanguage("he"));
    api.methods.mockResolvedValue({ email: true, google: false });
    open();

    expect(await screen.findByText("דרכי כניסה")).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "חיבור Google" }),
    ).toBeInTheDocument();
  });
});
