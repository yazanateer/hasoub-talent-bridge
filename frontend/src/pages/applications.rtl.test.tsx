import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import {
  adminDetail,
  adminItem,
  candidateApplication,
} from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminApplicationDetailPage from "./AdminApplicationDetailPage";
import AdminApplicationsPage from "./AdminApplicationsPage";
import CandidateApplicationsPage from "./CandidateApplicationsPage";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchOwnApplications: vi.fn(),
  fetchAdminApplications: vi.fn(),
  fetchAdminApplication: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

/** Physical-direction utilities that would break in right-to-left layout. */
const PHYSICAL = /(^|\s)(ml-|mr-|pl-|pr-|left-|right-|text-left|text-right)/;

function physicalClasses(container: HTMLElement): string[] {
  return [...container.querySelectorAll<HTMLElement>("[class]")]
    .map((element) => element.getAttribute("class") ?? "")
    .filter((classes) => PHYSICAL.test(classes));
}

beforeEach(() => {
  api.fetchOwnApplications.mockResolvedValue({
    items: [candidateApplication("Stale")],
    next_cursor: null,
  });
  api.fetchAdminApplications.mockResolvedValue({
    items: [adminItem({ needs_attention: true })],
    next_cursor: null,
    active_count: 1,
  });
  api.fetchAdminApplication.mockResolvedValue(adminDetail());
});

afterEach(async () => {
  vi.resetAllMocks();
  await i18n.changeLanguage("en");
});

describe.each(["ar", "he"])("the application screens in %s", (language) => {
  beforeEach(async () => {
    await i18n.changeLanguage(language);
  });

  it("sets the document direction to rtl", () => {
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe(language);
  });

  it("renders the candidate applications view with logical classes", async () => {
    const { container } = renderWithProviders(<CandidateApplicationsPage />);
    await screen.findByTestId("application-card");

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      i18n.t("applications.title"),
    );
    expect(screen.getByTestId("application-status")).toHaveTextContent(
      i18n.t("applications.status.Stale"),
    );
    // The reactivation group is named in the active language.
    expect(
      screen.getByRole("group", { name: i18n.t("applications.reactivate") }),
    ).toBeVisible();
    for (const button of screen.getAllByRole("button")) {
      expect(button).toHaveAccessibleName();
    }
    // Job titles and company names handle mixed direction.
    expect(screen.getByText("Backend Engineer")).toHaveAttribute("dir", "auto");
    expect(screen.getByText("Acme")).toHaveAttribute("dir", "auto");
    expect(physicalClasses(container)).toEqual([]);
    expect(container.textContent).not.toContain("applications.");
  });

  it("renders the admin applications view with logical classes and ltr ids", async () => {
    const { container } = renderWithProviders(<AdminApplicationsPage />);
    await screen.findAllByTestId("admin-application-row");

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      i18n.t("applications.admin.title"),
    );
    expect(
      screen.getByLabelText(i18n.t("applications.filters.job")),
    ).toHaveAttribute("dir", "ltr");
    expect(
      screen.getByLabelText(i18n.t("applications.filters.status")),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: i18n.t("applications.override.action"),
      }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("needs-attention")).toHaveTextContent(
      i18n.t("applications.admin.needsAttention"),
    );
    for (const cell of container.querySelectorAll("th")) {
      expect(cell.className).toContain("text-start");
    }
    expect(physicalClasses(container)).toEqual([]);
    expect(container.textContent).not.toContain("applications.");
  });

  it("renders the admin application detail with ltr ids", async () => {
    const { container } = renderWithProviders(
      <Routes>
        <Route
          path="/admin/applications/:applicationId"
          element={<AdminApplicationDetailPage />}
        />
      </Routes>,
      "/admin/applications/app-1",
    );
    await screen.findByRole("table", {
      name: i18n.t("applications.timeline.title"),
    });

    for (const id of container.querySelectorAll(".font-mono")) {
      expect(id).toHaveAttribute("dir", "ltr");
    }
    expect(screen.getByTestId("override-marker")).toHaveTextContent(
      i18n.t("applications.timeline.override"),
    );
    expect(physicalClasses(container)).toEqual([]);
    expect(container.textContent).not.toContain("applications.");
  });
});
