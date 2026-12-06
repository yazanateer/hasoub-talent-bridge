import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import i18n from "@/i18n";
import { INTENT_STORAGE_KEY } from "@/lib/auth/returnIntent";
import { renderWithProviders } from "@/test/renderWithProviders";
import { RequestReferralCta } from "./RequestReferralCta";
afterEach(() => {
  window.sessionStorage.clear();
});
describe("RequestReferralCta", () => {
  it("stores the path and intent and offers both choices", () => {
    renderWithProviders(
      <RequestReferralCta jobId="job-1" referralAvailable enabled />,
    );
    expect(screen.queryByTestId("referral-choices")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Request referral" }));
    expect(
      JSON.parse(window.sessionStorage.getItem(INTENT_STORAGE_KEY) ?? "null"),
    ).toEqual({ intent: "request_referral", path: "/candidate/jobs/job-1" });
    expect(screen.getByRole("link", { name: /register/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /sign in/i })).toBeTruthy();
  });
  it("shows the three statements without interaction", () => {
    renderWithProviders(
      <RequestReferralCta jobId="job-1" referralAvailable enabled />,
    );
    for (const key of [
      "accountNeeded",
      "hlReviews",
      "applyOnCompanySite",
    ] as const) {
      expect(
        screen.getByText(i18n.t(`publicJobs.referral.${key}`)),
      ).toBeTruthy();
    }
  });
  it("is disabled with a reason of at most 120 characters", () => {
    renderWithProviders(
      <RequestReferralCta jobId="job-1" referralAvailable enabled={false} />,
    );
    const button = screen.getByRole("button", { name: "Request referral" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    const reason = screen.getByTestId("referral-disabled-reason");
    expect(reason.textContent?.length ?? 0).toBeGreaterThan(0);
    for (const lng of ["en", "ar", "he"]) {
      expect(
        i18n.getFixedT(lng)("publicJobs.referral.disabledReason").length,
      ).toBeLessThanOrEqual(120);
    }
    fireEvent.click(button);
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBeNull();
  });
  it("renders nothing when the flag is missing or false", () => {
    const { container, rerender } = renderWithProviders(
      <RequestReferralCta jobId="job-1" enabled />,
    );
    expect(container.innerHTML).toBe("");
    rerender(<RequestReferralCta jobId="job-1" referralAvailable={false} />);
    expect(screen.queryByTestId("request-referral-cta")).toBeNull();
  });
  it("renders no Referrer name, contact or external link", () => {
    renderWithProviders(
      <RequestReferralCta jobId="job-1" referralAvailable enabled />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Request referral" }));
    const hrefs = screen
      .getAllByRole("link")
      .map((a) => a.getAttribute("href") ?? "");
    expect(hrefs.every((h) => h.startsWith("/"))).toBe(true);
    expect(screen.queryByText(/@|https?:\/\//)).toBeNull();
  });
});
