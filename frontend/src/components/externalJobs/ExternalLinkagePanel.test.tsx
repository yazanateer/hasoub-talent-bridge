import { act, screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import AdminJobDetailPage from "@/pages/AdminJobDetailPage";
import { renderWithProviders } from "@/test/renderWithProviders";

function job(external_linkage: unknown) {
  return {
    id: "j1",
    title: "Backend Engineer",
    company_name: "Acme",
    location: "Haifa",
    is_remote: false,
    employment_type: "Full_Time",
    seniority: "Mid",
    description: "Build",
    salary: null,
    application_link: "https://jobs.example.com/acme/1001/apply",
    expiry_date: "2027-01-01",
    required_skills: [],
    nice_to_have_skills: [],
    source: "HL_Posted",
    posted_by: "admin-1",
    status: "Open",
    is_open: true,
    revision: 1,
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-01T00:00:00Z",
    allowed_transitions: [],
    closed_reason: null,
    closed_at: null,
    history: [],
    external_linkage,
  };
}

function renderJob(body: unknown) {
  vi.spyOn(api, "get").mockResolvedValue({ data: body });
  return renderWithProviders(
    <Routes>
      <Route path="/admin/jobs/:jobId" element={<AdminJobDetailPage />} />
    </Routes>,
    "/admin/jobs/j1",
  );
}

afterEach(async () => {
  vi.restoreAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Linkage on the HL_Admin job detail (external-job-feed 16.2)", () => {
  it("shows where a Linked_Job came from", async () => {
    renderJob(
      job({
        canonical_source_url: "https://jobs.example.com/acme/1001",
        review_item_id: "ver-1",
        provider: "greenhouse",
        external_company_id: "co-1",
        external_company: "Acme Ltd",
      }),
    );
    const panel = await screen.findByTestId("external-linkage");
    expect(panel).toHaveTextContent("Greenhouse");
    expect(panel).toHaveTextContent("Acme Ltd");
    const source = within(panel).getByRole("link", {
      name: /Open the source page/,
    });
    expect(source).toHaveAttribute(
      "href",
      "https://jobs.example.com/acme/1001",
    );
    expect(source).toHaveAttribute("rel", "noopener noreferrer");
    expect(source).toHaveAttribute("target", "_blank");
    expect(
      within(panel).getByRole("link", { name: "Open the review item" }),
    ).toHaveAttribute("href", "/admin/external-jobs/review/ver-1");
  });

  it("shows nothing for an ordinary job", async () => {
    renderJob(job(null));
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Backend Engineer",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("external-linkage")).toBeNull();
  });

  it("is shown in Arabic", async () => {
    await act(() => i18n.changeLanguage("ar"));
    renderJob(
      job({
        canonical_source_url: "https://jobs.example.com/acme/1001",
        review_item_id: "ver-1",
        provider: "greenhouse",
        external_company_id: "co-1",
        external_company: "Acme Ltd",
      }),
    );
    const panel = await screen.findByTestId("external-linkage");
    expect(within(panel).getByRole("heading")).toHaveTextContent(
      "المصدر الخارجي",
    );
  });
});
