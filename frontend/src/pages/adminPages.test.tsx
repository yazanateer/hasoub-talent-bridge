import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import App from "@/App";
import * as adminApi from "@/lib/candidates/adminApi";
import type {
  CandidatePageAdmin,
  CandidateRecordAdmin,
} from "@/lib/candidates/adminApi";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as referrersApi from "@/lib/referrers/referrersApi";
import * as schedulingApi from "@/lib/scheduling/schedulingApi";
import type { MeetingAdmin } from "@/lib/scheduling/schedulingApi";
import { apiError, networkError } from "@/test/authTestUtils";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/candidates/adminApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/adminApi")>()),
  fetchCandidatePage: vi.fn(),
  fetchRegisteredCount: vi.fn(),
  moveToReview: vi.fn(),
  fetchCandidateAdmin: vi.fn(),
  fetchReviewQueue: vi.fn(),
}));
vi.mock("@/lib/scheduling/schedulingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/scheduling/schedulingApi")>()),
  fetchPendingOutcome: vi.fn(),
  fetchMeetingsOnDay: vi.fn(),
}));
vi.mock("@/lib/referrers/referrersApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrers/referrersApi")>()),
  fetchApprovalQueue: vi.fn(),
}));

const candidates = vi.mocked(adminApi);
const scheduling = vi.mocked(schedulingApi);
const referrers = vi.mocked(referrersApi);

function record(
  id: string,
  name: string,
  overrides: Partial<CandidateRecordAdmin> = {},
): CandidateRecordAdmin {
  return {
    id,
    account_identifier: `acc-${id}`,
    is_current: true,
    lifecycle_state: "Registered",
    decline_message: null,
    declined_at: null,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    full_name: name,
    contact_email: `${id}@example.org`,
    phone_number: "+972500000000",
    location: "Haifa",
    years_experience: 2,
    ...overrides,
  };
}

function page(
  items: CandidateRecordAdmin[],
  total = items.length,
  next_cursor: string | null = null,
): CandidatePageAdmin {
  return { items, total, next_cursor };
}

function meeting(id: string, recordId: string, start: string): MeetingAdmin {
  return {
    id,
    record_id: recordId,
    status: "Confirmed",
    start,
    duration_minutes: 30,
    format: { kind: "video", detail: "https://meet.example.org/x" },
    owner_admin_account_id: "admin-1",
    cancel_reason: null,
    cancelled_by_role: null,
    reschedule_requests: [],
    outcome: null,
  };
}

beforeEach(() => {
  vi.resetAllMocks();
  setTokens({ accessToken: "t", refreshToken: null });
  fetchMe.mockResolvedValue({
    id: "admin-1",
    email: "admin@example.org",
    role: "HL_Admin",
    account_state: "Active",
    created_at: "2026-10-01T00:00:00Z",
  });
  candidates.fetchRegisteredCount.mockResolvedValue(0);
  scheduling.fetchPendingOutcome.mockResolvedValue([]);
  scheduling.fetchMeetingsOnDay.mockResolvedValue([]);
  referrers.fetchApprovalQueue.mockResolvedValue([]);
});

afterEach(async () => {
  clearSession();
  await act(() => i18n.changeLanguage("en"));
});

function navEntry(name: RegExp) {
  const nav = screen.getByRole("navigation", { name: "Main navigation" });
  return within(nav).getByRole("link", { name });
}

describe("New registrations (requirement 6)", () => {
  it("moves a candidate to review, updates the badge and confirms", async () => {
    candidates.fetchRegisteredCount.mockResolvedValue(2);
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara Haddad"), record("r2", "نور خليل")]),
    );
    candidates.moveToReview.mockResolvedValue(
      record("r1", "Sara Haddad", { lifecycle_state: "Under_Review" }),
    );
    renderWithProviders(<App />, "/admin/new-registrations");
    const rows = await screen.findAllByTestId("registration-row");
    expect(rows).toHaveLength(2);
    await waitFor(() =>
      expect(navEntry(/New registrations/)).toHaveTextContent("2"),
    );

    candidates.fetchRegisteredCount.mockResolvedValue(1);
    fireEvent.click(
      within(rows[0]!).getByRole("button", { name: "Move to review" }),
    );
    await waitFor(() =>
      expect(candidates.moveToReview).toHaveBeenCalledWith("r1"),
    );
    expect(await screen.findByTestId("toast")).toHaveTextContent(
      "Sara Haddad moved to review.",
    );
    expect(
      within(screen.getByTestId("toast")).getByRole("link", {
        name: "Open the review queue",
      }),
    ).toHaveAttribute("href", "/admin/review");
    await waitFor(() =>
      expect(screen.getAllByTestId("registration-row")).toHaveLength(1),
    );
    await waitFor(() =>
      expect(navEntry(/New registrations/)).toHaveTextContent("1"),
    );
  });

  it("disables only the pending row's action", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara"), record("r2", "Omar")]),
    );
    candidates.moveToReview.mockReturnValue(new Promise(() => undefined));
    renderWithProviders(<App />, "/admin/new-registrations");
    const rows = await screen.findAllByTestId("registration-row");
    fireEvent.click(
      within(rows[0]!).getByRole("button", { name: "Move to review" }),
    );
    expect(
      await within(rows[0]!).findByRole("button", { name: "Moving…" }),
    ).toBeDisabled();
    expect(
      within(rows[1]!).getByRole("button", { name: "Move to review" }),
    ).toBeEnabled();
  });

  it("shows the current status when the state changed meanwhile", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara")]),
    );
    const conflict = apiError(409, "transition_not_permitted");
    (
      conflict.response!.data as { error: Record<string, unknown> }
    ).error.current_status = "Declined";
    candidates.moveToReview.mockRejectedValue(conflict);
    renderWithProviders(<App />, "/admin/new-registrations");
    fireEvent.click(
      await screen.findByRole("button", { name: "Move to review" }),
    );
    const toast = await screen.findByTestId("toast");
    expect(within(toast).getByTestId("changed-status")).toHaveTextContent(
      "Declined",
    );
    expect(toast).not.toHaveTextContent("moved to review.");
    await waitFor(() =>
      expect(candidates.fetchCandidatePage).toHaveBeenCalledTimes(2),
    );
  });

  it("keeps the row and re-enables the action on another failure", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara")]),
    );
    candidates.moveToReview.mockRejectedValue(networkError());
    renderWithProviders(<App />, "/admin/new-registrations");
    fireEvent.click(
      await screen.findByRole("button", { name: "Move to review" }),
    );
    expect(await screen.findByTestId("toast")).toHaveTextContent(
      "could not be moved to review",
    );
    expect(screen.getAllByTestId("registration-row")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Move to review" }),
    ).toBeEnabled();
  });

  it("explains an empty list and links to the review queue", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(page([]));
    renderWithProviders(<App />, "/admin/new-registrations");
    const empty = await screen.findByTestId("registrations-empty");
    expect(empty).toHaveTextContent("No new registrations are waiting");
    expect(
      within(empty).getByRole("link", { name: "Open the review queue" }),
    ).toHaveAttribute("href", "/admin/review");
  });

  it("shows a retryable error when the list fails", async () => {
    candidates.fetchCandidatePage.mockRejectedValueOnce(networkError());
    candidates.fetchCandidatePage.mockResolvedValueOnce(page([]));
    renderWithProviders(<App />, "/admin/new-registrations");
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(
      await screen.findByTestId("registrations-empty"),
    ).toBeInTheDocument();
  });

  it("shows 'not provided' for an empty field", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara", { location: "" })]),
    );
    renderWithProviders(<App />, "/admin/new-registrations");
    const row = await screen.findByTestId("registration-row");
    expect(row).toHaveTextContent("Not provided");
  });
});

describe("Candidate directory (requirements 6.8, 6.13, 6.14)", () => {
  it("filters by state, searches by name and pages with Load more", async () => {
    candidates.fetchCandidatePage.mockImplementation(async ({ cursor }) =>
      cursor
        ? page([record("r3", "Lina")], 3)
        : page([record("r1", "Sara"), record("r2", "Omar")], 3, "c1"),
    );
    renderWithProviders(<App />, "/admin/candidates");
    expect(await screen.findAllByTestId("directory-row")).toHaveLength(2);
    expect(screen.getByText("3 candidates found")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByTestId("directory-row")).toHaveLength(3),
    );

    fireEvent.change(screen.getByLabelText("Status"), {
      target: { value: "Declined" },
    });
    await waitFor(() =>
      expect(candidates.fetchCandidatePage).toHaveBeenLastCalledWith(
        expect.objectContaining({ state: "Declined" }),
      ),
    );

    fireEvent.change(screen.getByLabelText("Search by name"), {
      target: { value: "sa" },
    });
    await waitFor(
      () =>
        expect(candidates.fetchCandidatePage).toHaveBeenLastCalledWith(
          expect.objectContaining({ q: "sa", state: "Declined" }),
        ),
      { timeout: 2000 },
    );
  });

  it("links each row to the record and file pages", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(
      page([record("r1", "Sara")]),
    );
    renderWithProviders(<App />, "/admin/candidates");
    const row = await screen.findByTestId("directory-row");
    expect(within(row).getByRole("link", { name: "Sara" })).toHaveAttribute(
      "href",
      "/admin/candidates/r1",
    );
    expect(
      within(row).getByRole("link", { name: "Open file" }),
    ).toHaveAttribute("href", "/admin/candidates/r1/file");
    expect(
      within(document.getElementById("main-content")!).getByRole("link", {
        name: "Candidate search and ranking",
      }),
    ).toBeInTheDocument();
  });

  it("offers to clear filters when nothing matches", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(page([]));
    renderWithProviders(<App />, "/admin/candidates?q=zz&state=Placed");
    const empty = await screen.findByTestId("directory-empty");
    fireEvent.click(
      within(empty).getByRole("button", { name: "Clear filters" }),
    );
    await waitFor(() =>
      expect(candidates.fetchCandidatePage).toHaveBeenLastCalledWith(
        expect.objectContaining({ q: undefined, state: undefined }),
      ),
    );
    expect(screen.getByLabelText("Search by name")).toHaveValue("");
  });
});

describe("Scheduling overview (requirement 7)", () => {
  it("lists awaiting write-up above the rest, with names and status", async () => {
    scheduling.fetchPendingOutcome.mockResolvedValue([
      meeting("m-old", "r1", "2026-11-01T08:00:00Z"),
    ]);
    // Every day returns the same meetings: duplicates must collapse by id.
    scheduling.fetchMeetingsOnDay.mockResolvedValue([
      meeting("m-old", "r1", "2026-11-01T08:00:00Z"),
      meeting("m-late", "r2", "2026-12-05T10:00:00Z"),
      meeting("m-soon", "r2", "2026-12-04T10:00:00Z"),
    ]);
    candidates.fetchCandidateAdmin.mockImplementation(async (id) =>
      record(id, id === "r1" ? "Sara" : "Omar"),
    );
    renderWithProviders(<App />, "/admin/scheduling");
    const awaiting = await screen.findByTestId("section-awaiting");
    const upcoming = screen.getByTestId("section-upcoming");
    expect(within(awaiting).getAllByTestId("meeting-row")).toHaveLength(1);
    const later = within(upcoming).getAllByTestId("meeting-row");
    expect(later.map((row) => row.querySelector("time")?.dateTime)).toEqual([
      "2026-12-04T10:00:00Z",
      "2026-12-05T10:00:00Z",
    ]);
    expect(
      await within(awaiting).findByRole("link", { name: "Sara" }),
    ).toHaveAttribute("href", "/admin/candidates/r1#scheduling");
    expect(within(awaiting).getByTestId("meeting-status")).toHaveTextContent(
      "Confirmed",
    );
    expect(scheduling.fetchMeetingsOnDay).toHaveBeenCalledTimes(7);
    fireEvent.click(screen.getByRole("button", { name: "Show 7 more days" }));
    await waitFor(() =>
      expect(scheduling.fetchMeetingsOnDay).toHaveBeenCalledTimes(14),
    );
  });

  it("explains when there are no meetings", async () => {
    renderWithProviders(<App />, "/admin/scheduling");
    expect(await screen.findByTestId("scheduling-empty")).toHaveTextContent(
      "No one-on-one meetings yet",
    );
  });

  it("shows a plain error with retry and no stale rows", async () => {
    scheduling.fetchPendingOutcome.mockRejectedValueOnce(networkError());
    renderWithProviders(<App />, "/admin/scheduling");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Meetings could not be loaded.");
    expect(screen.queryByTestId("meeting-row")).not.toBeInTheDocument();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("scheduling-empty")).toBeInTheDocument();
  });

  it("is not mounted for a Candidate, so no meeting is requested", async () => {
    fetchMe.mockResolvedValue({
      id: "c",
      email: "c@example.org",
      role: "Candidate",
      account_state: "Active",
      created_at: "2026-10-01T00:00:00Z",
    });
    renderWithProviders(<App />, "/admin/scheduling");
    expect(
      await screen.findByRole("heading", { name: "Not authorized" }),
    ).toBeInTheDocument();
    expect(scheduling.fetchPendingOutcome).not.toHaveBeenCalled();
    expect(scheduling.fetchMeetingsOnDay).not.toHaveBeenCalled();
  });
});

describe("Admin home (design 3.11, requirement 8.11)", () => {
  it("shows the three counts as text and no navigation links", async () => {
    candidates.fetchRegisteredCount.mockResolvedValue(4);
    referrers.fetchApprovalQueue.mockResolvedValue([
      {} as referrersApi.ReferrerProfileAdmin,
    ]);
    scheduling.fetchPendingOutcome.mockResolvedValue([
      meeting("m", "r", "2026-11-01T08:00:00Z"),
      meeting("n", "r", "2026-11-01T09:00:00Z"),
    ]);
    renderWithProviders(<App />, "/admin");
    expect(
      await screen.findByRole("heading", { name: "Admin home" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByTestId("admin-count-newRegistrations"),
      ).toHaveTextContent("4"),
    );
    expect(
      screen.getByTestId("admin-count-pendingReferrers"),
    ).toHaveTextContent("1");
    expect(screen.getByTestId("admin-count-awaitingWriteUp")).toHaveTextContent(
      "2",
    );
    const main = document.getElementById("main-content")!;
    expect(within(main).queryAllByRole("link")).toHaveLength(0);
  });
  it("shows the brand band above the page's one level-one heading", async () => {
    renderWithProviders(<App />, "/admin");
    const heading = await screen.findByRole("heading", {
      level: 1,
      name: "Admin home",
    });
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const band = screen.getByTestId("brand-band");
    expect(
      band.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("shows no brand band on other admin pages", async () => {
    candidates.fetchCandidatePage.mockResolvedValue(page([]));
    renderWithProviders(<App />, "/admin/candidates");
    expect(
      await screen.findByRole("heading", { level: 1 }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("brand-band")).toBeNull();
  });
});
