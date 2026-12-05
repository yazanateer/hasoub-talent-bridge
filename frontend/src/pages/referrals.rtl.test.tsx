import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as referralsApi from "@/lib/referrals/referralsApi";
import {
  adminReferralDetail,
  adminReferralItem,
  candidateReferral,
  referrerReferral,
} from "@/test/referralFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminReferralRequestDetailPage from "./AdminReferralRequestDetailPage";
import AdminReferralRequestsPage from "./AdminReferralRequestsPage";
import CandidateReferralRequestDetailPage from "./CandidateReferralRequestDetailPage";
import CandidateReferralRequestsPage from "./CandidateReferralRequestsPage";
import ReferrerReferralRequestDetailPage from "./ReferrerReferralRequestDetailPage";
import ReferrerReferralRequestsPage from "./ReferrerReferralRequestsPage";

vi.mock("@/lib/referrals/referralsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrals/referralsApi")>()),
  fetchOwnReferralRequests: vi.fn(),
  fetchOwnReferralRequest: vi.fn(),
  fetchOwnReferralHistory: vi.fn(),
  fetchAdminReferralRequests: vi.fn(),
  fetchAdminReferralRequest: vi.fn(),
  fetchReferrerReferralRequests: vi.fn(),
  fetchReferrerReferralRequest: vi.fn(),
}));
const api = vi.mocked(referralsApi);

/** Physical-direction utilities that would break in right-to-left layout. */
const PHYSICAL = /(^|\s)(ml-|mr-|pl-|pr-|left-|right-|text-left|text-right)/;
// An English job title and an Arabic name side by side: each keeps its own order.
const MIXED_NAME = "سارة خليل (Sara)";
const MIXED_TITLE = "Backend Engineer - مهندس";

function detail(path: string, route: string, element: ReactElement) {
  return renderWithProviders(
    <Routes>
      <Route path={route} element={element} />
    </Routes>,
    path,
  );
}

const PAGES: [string, () => ReturnType<typeof renderWithProviders>, string][] =
  [
    [
      "candidate list",
      () => renderWithProviders(<CandidateReferralRequestsPage />),
      "referrals.title",
    ],
    [
      "candidate detail",
      () =>
        detail(
          "/candidate/referral-requests/ref-1",
          "/candidate/referral-requests/:requestId",
          <CandidateReferralRequestDetailPage />,
        ),
      "",
    ],
    [
      "admin list",
      () => renderWithProviders(<AdminReferralRequestsPage />),
      "referrals.admin.title",
    ],
    [
      "admin detail",
      () =>
        detail(
          "/admin/referral-requests/ref-1",
          "/admin/referral-requests/:requestId",
          <AdminReferralRequestDetailPage />,
        ),
      "referrals.detail.adminTitle",
    ],
    [
      "referrer list",
      () => renderWithProviders(<ReferrerReferralRequestsPage />),
      "referrals.referrer.title",
    ],
    [
      "referrer detail",
      () =>
        detail(
          "/referrer/referral-requests/ref-1",
          "/referrer/referral-requests/:requestId",
          <ReferrerReferralRequestDetailPage />,
        ),
      "referrals.detail.referrerTitle",
    ],
  ];

beforeEach(() => {
  const candidate = candidateReferral("Requested", { job_title: MIXED_TITLE });
  api.fetchOwnReferralRequests.mockResolvedValue({
    items: [candidate],
    next_cursor: null,
    total_count: 1,
  });
  api.fetchOwnReferralRequest.mockResolvedValue(candidate);
  api.fetchOwnReferralHistory.mockResolvedValue([
    {
      to_status: "Requested",
      actor_kind: "Candidate",
      created_at: "2026-11-18T09:00:00+00:00",
    },
  ]);
  api.fetchAdminReferralRequests.mockResolvedValue({
    items: [
      adminReferralItem("Requested", { candidate_full_name: MIXED_NAME }),
    ],
    next_cursor: null,
    total_count: 1,
    requested_count: 1,
  });
  api.fetchAdminReferralRequest.mockResolvedValue(
    adminReferralDetail("Requested", { candidate_full_name: MIXED_NAME }),
  );
  api.fetchReferrerReferralRequests.mockResolvedValue({
    items: [
      referrerReferral("Sent_To_Referrer", { candidate_full_name: MIXED_NAME }),
    ],
    next_cursor: null,
    total_count: 1,
  });
  api.fetchReferrerReferralRequest.mockResolvedValue(
    referrerReferral("Sent_To_Referrer", { candidate_full_name: MIXED_NAME }),
  );
});

afterEach(async () => {
  vi.resetAllMocks();
  await i18n.changeLanguage("en");
});

describe.each(["en", "ar", "he"])(
  "referral pages in %s (12.16-12.20)",
  (language) => {
    beforeEach(async () => {
      await i18n.changeLanguage(language);
    });

    it("sets the document direction", () => {
      expect(document.documentElement.dir).toBe(
        language === "en" ? "ltr" : "rtl",
      );
    });

    it.each(PAGES)(
      "renders the %s localized and RTL-safe",
      async (_, render, titleKey) => {
        const { container } = render();
        const heading = await screen.findByRole("heading", { level: 1 });
        if (titleKey) expect(heading).toHaveTextContent(i18n.t(titleKey));
        await waitFor(() =>
          expect(container.querySelector("[role=status]")).toBeNull(),
        );
        // No untranslated key, no physical-direction utility, every control named.
        expect(container.textContent).not.toMatch(/referrals\.[a-zA-Z]/);
        const physical = [...container.querySelectorAll<HTMLElement>("[class]")]
          .map((el) => el.getAttribute("class") ?? "")
          .filter((classes) => PHYSICAL.test(classes));
        expect(physical).toEqual([]);
        for (const control of [
          ...screen.queryAllByRole("button"),
          ...screen.queryAllByRole("link"),
        ]) {
          expect(control).toHaveAccessibleName();
        }
        // Status is a text label, not colour alone.
        for (const badge of screen.queryAllByTestId("referral-status")) {
          expect(badge.textContent?.trim()).not.toBe("");
        }
        // Wide content scrolls inside its own region, never the page (12.20).
        for (const table of container.querySelectorAll("table")) {
          expect(table.closest(".overflow-x-auto")).not.toBeNull();
        }
      },
    );

    it("isolates mixed-script names and titles as bidirectional text", async () => {
      renderWithProviders(<AdminReferralRequestsPage />);
      expect(await screen.findByText(MIXED_NAME)).toHaveAttribute(
        "dir",
        "auto",
      );
    });
  },
);

describe("confirmation steps are keyboard accessible (12.19)", () => {
  it("moves focus in, closes on Escape and returns focus to the trigger", async () => {
    renderWithProviders(
      <Routes>
        <Route
          path="/referrer/referral-requests/:requestId"
          element={<ReferrerReferralRequestDetailPage />}
        />
      </Routes>,
      "/referrer/referral-requests/ref-1",
    );
    const trigger = await screen.findByTestId("mark-referred");
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("alertdialog");
    await waitFor(() =>
      expect(dialog.contains(document.activeElement)).toBe(true),
    );
    expect(
      within(dialog).getByRole("button", { name: "Mark as referred" }),
    ).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });
});
