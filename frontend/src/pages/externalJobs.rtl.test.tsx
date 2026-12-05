import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactElement } from "react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalCompaniesPage from "@/pages/AdminExternalCompaniesPage";
import AdminExternalIngestionRunsPage from "@/pages/AdminExternalIngestionRunsPage";
import AdminExternalReviewDetailPage from "@/pages/AdminExternalReviewDetailPage";
import AdminExternalReviewQueuePage from "@/pages/AdminExternalReviewQueuePage";
import {
  company,
  reviewItem,
  run,
  runDetail,
  source,
  summary,
} from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchCompanies: vi.fn(),
  fetchReviewCount: vi.fn(),
  fetchRuns: vi.fn(),
  fetchRun: vi.fn(),
  fetchTriggerState: vi.fn(),
  fetchReviewQueue: vi.fn(),
  fetchNeedsProcessing: vi.fn(),
  fetchReviewItem: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

/** Physical-direction utilities that would break in right-to-left layout. */
const PHYSICAL =
  /(^|\s)(ml-|mr-|pl-|pr-|left-|right-|text-left|text-right|rounded-[lr]-|border-[lr](\s|-|$))/;
/** 360 px is 22.5rem: no fixed or minimum width above it outside a scrolling table. */
const WIDE = /(^|\s)(w|min-w)-(\[|\d{3}|7[2-9]|8\d|9\d|screen)/;

const SCREENS: [string, () => ReactElement, string][] = [
  ["companies", () => <AdminExternalCompaniesPage />, "external-source-row"],
  ["runs", () => <AdminExternalIngestionRunsPage />, "ingestion-run-row"],
  ["queue", () => <AdminExternalReviewQueuePage />, "review-queue-row"],
  [
    "detail",
    () => (
      <Routes>
        <Route
          path="/admin/external-jobs/review/:reviewItemId"
          element={<AdminExternalReviewDetailPage />}
        />
      </Routes>
    ),
    "decision",
  ],
];

function path(name: string): string {
  return name === "detail" ? "/admin/external-jobs/review/ver-1" : "/";
}

beforeEach(() => {
  api.fetchCompanies.mockResolvedValue([
    company({
      sources: [
        source(),
        source({ id: "src-2", enabled: false, latest_approval: null }),
      ],
    }),
  ]);
  api.fetchReviewCount.mockResolvedValue(1);
  api.fetchRuns.mockResolvedValue([run()]);
  api.fetchRun.mockResolvedValue(runDetail());
  api.fetchTriggerState.mockResolvedValue({
    enabled: true,
    active_run_id: null,
  });
  api.fetchReviewQueue.mockResolvedValue({
    items: [summary({ duplicate_strength: "possible", has_warnings: true })],
    next_cursor: null,
  });
  api.fetchNeedsProcessing.mockResolvedValue([]);
  api.fetchReviewItem.mockResolvedValue(
    reviewItem({ needs_value: ["seniority"] }),
  );
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe.each(["ar", "he"])(
  "the external-job-feed screens in %s (20.2)",
  (language) => {
    beforeEach(async () => {
      await act(() => i18n.changeLanguage(language));
    });

    it.each(SCREENS)(
      "lays out %s right to left with logical classes only",
      async (name, ui, ready) => {
        const { container } = renderWithProviders(ui(), path(name));
        await screen.findAllByTestId(ready);
        expect(document.documentElement).toHaveAttribute("dir", "rtl");
        const physical = [...container.querySelectorAll("[class]")]
          .map((el) => el.getAttribute("class") ?? "")
          .filter((classes) => PHYSICAL.test(classes));
        expect(physical).toEqual([]);
        // No layout container sets its own direction; text spans may (dir=auto/ltr).
        for (const el of container.querySelectorAll(
          "div[dir], main[dir], section[dir]",
        )) {
          expect(el.getAttribute("dir")).not.toBe("rtl");
        }
      },
    );

    it.each(SCREENS)(
      "labels every control on %s and keeps it keyboard operable",
      async (name, ui, ready) => {
        const { container } = renderWithProviders(ui(), path(name));
        await screen.findAllByTestId(ready);
        const controls = [
          ...screen.queryAllByRole("textbox"),
          ...screen.queryAllByRole("combobox"),
          ...screen.queryAllByRole("checkbox"),
          ...screen.queryAllByRole("button"),
          ...screen.queryAllByRole("link"),
        ];
        expect(controls.length).toBeGreaterThan(0);
        for (const control of controls) {
          expect(control).toHaveAccessibleName();
          expect(control.getAttribute("tabindex")).not.toBe("-1");
        }
        // Every interactive element is a native control, so the keyboard reaches it.
        for (const el of container.querySelectorAll(
          "[onclick], [role=button]",
        )) {
          expect(["BUTTON", "A"]).toContain(el.tagName);
        }
      },
    );

    it.each(SCREENS)(
      "fits %s in 360 px with 44 px targets",
      async (name, ui, ready) => {
        const { container } = renderWithProviders(ui(), path(name));
        await screen.findAllByTestId(ready);
        const wide = [...container.querySelectorAll("[class]")]
          .filter((el) => !el.closest("[role=region]")) // tables scroll inside their region
          .map((el) => el.getAttribute("class") ?? "")
          .filter((classes) => WIDE.test(classes));
        expect(wide).toEqual([]);
        const small = [
          ...container.querySelectorAll(
            "button, select, input:not([type=checkbox]), textarea",
          ),
        ].filter(
          (el) => !/(^|\s)(min-h-11|h-11|min-h-24)(\s|$)/.test(el.className),
        );
        expect(small.map((el) => el.outerHTML.slice(0, 120))).toEqual([]);
      },
    );

    it("shows status, strength and warnings with text and an icon", async () => {
      renderWithProviders(<AdminExternalReviewQueuePage />);
      const [row] = await screen.findAllByTestId("review-queue-row");
      const badge = within(row!).getByTestId("duplicate-flag");
      expect(badge.textContent?.trim()).not.toBe("");
      expect(badge.querySelector("svg")).not.toBeNull();
      const warning = within(row!).getByTestId("has-warnings");
      expect(warning.textContent?.trim()).not.toBe("");
      expect(warning.querySelector("svg")).not.toBeNull();
    });

    it("moves focus into the disable dialog and back to its trigger", async () => {
      renderWithProviders(<AdminExternalCompaniesPage />);
      const [row] = await screen.findAllByTestId("external-source-row");
      const trigger = within(row!).getByRole("button");
      trigger.focus();
      fireEvent.click(trigger);
      const dialog = await screen.findByRole("alertdialog");
      await waitFor(() =>
        expect(dialog.contains(document.activeElement)).toBe(true),
      );
      fireEvent.keyDown(document.activeElement ?? dialog, { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
      await waitFor(() => expect(trigger).toHaveFocus());
    });

    it("announces the needs-value field as required", async () => {
      renderWithProviders(SCREENS[3]![1](), path("detail"));
      await screen.findByTestId("decision");
      const required = document.querySelectorAll("[aria-required=true]");
      expect(required).toHaveLength(1);
      expect(required[0]).toHaveAccessibleName();
    });
  },
);
