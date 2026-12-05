import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalSourceFormPage from "@/pages/AdminExternalSourceFormPage";
import { company, source } from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchCompany: vi.fn(),
  createCompany: vi.fn(),
  updateCompany: vi.fn(),
  createSource: vi.fn(),
  approveSource: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

function failure(code: string): AxiosError {
  return new AxiosError("failed", "ERR", undefined, undefined, {
    status: 409,
    statusText: "",
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: { code } },
  });
}

function renderAt(path: string) {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/external-jobs/companies/new"
        element={<AdminExternalSourceFormPage />}
      />
      <Route
        path="/admin/external-jobs/companies/:companyId"
        element={<AdminExternalSourceFormPage />}
      />
    </Routes>,
    path,
  );
}

const awaiting = source({ enabled: false, latest_approval: null });

beforeEach(() => {
  api.fetchCompany.mockResolvedValue(company({ sources: [awaiting] }));
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Company and source forms (external-job-feed 18.2)", () => {
  it("requires a company name and creates the company", async () => {
    api.createCompany.mockResolvedValue(company({ id: "co-9" }));
    renderAt("/admin/external-jobs/companies/new");
    fireEvent.click(screen.getByRole("button", { name: "Create company" }));
    expect(
      await screen.findByText("This field is required."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Company name/)).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    fireEvent.change(screen.getByLabelText(/Company name/), {
      target: { value: "Acme" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create company" }));
    await waitFor(() => expect(api.createCompany).toHaveBeenCalledWith("Acme"));
  });

  it("offers the Provider_Allowlist and keeps the input when adding fails", async () => {
    api.createSource.mockRejectedValue(failure("conflict"));
    renderAt("/admin/external-jobs/companies/co-1");
    const provider = await screen.findByLabelText(/Provider/);
    expect(
      within(provider)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual([
      "Greenhouse",
      "Lever",
      "Ashby",
      "Workable",
      "Structured career page",
      "Local fixture",
    ]);
    const identifier = screen.getByLabelText(/Board identifier/);
    fireEvent.change(identifier, { target: { value: "acme" } });
    fireEvent.click(screen.getByRole("button", { name: "Add source" }));
    expect(await screen.findByTestId("source-form-error")).toHaveTextContent(
      "This changed in the meantime.",
    );
    expect(identifier).toHaveValue("acme");
    expect(api.createSource).toHaveBeenCalledWith("co-1", {
      provider: "greenhouse",
      source_identifier: "acme",
    });
  });

  it("approves only after the basis note is filled in", async () => {
    api.approveSource.mockResolvedValue({
      ...source(),
      approvals: [],
      audit: [],
    });
    renderAt("/admin/external-jobs/companies/co-1");
    const card = await screen.findByTestId("source-card");
    expect(card).toHaveTextContent("Awaiting approval");
    const open = within(card).getByRole("button", { name: "Approve" });
    fireEvent.click(open);
    const dialog = await screen.findByRole("alertdialog");
    const approve = within(dialog).getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    const note = within(dialog).getByLabelText(/Basis for reading/);
    await waitFor(() =>
      expect(dialog.contains(document.activeElement)).toBe(true),
    );
    fireEvent.change(note, { target: { value: "   " } });
    expect(approve).toBeDisabled();
    fireEvent.change(note, { target: { value: "Public board terms" } });
    expect(approve).toBeEnabled();
    fireEvent.click(approve);
    await waitFor(() =>
      expect(api.approveSource).toHaveBeenCalledWith(
        "co-1",
        "src-1",
        "Public board terms",
      ),
    );
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
  });

  it("keeps the note and shows the error when approval fails", async () => {
    api.approveSource.mockRejectedValue(failure("dependency_unavailable"));
    renderAt("/admin/external-jobs/companies/co-1");
    fireEvent.click(
      within(await screen.findByTestId("source-card")).getByRole("button", {
        name: "Approve",
      }),
    );
    const dialog = await screen.findByRole("alertdialog");
    const note = within(dialog).getByLabelText(/Basis for reading/);
    fireEvent.change(note, { target: { value: "Permission by email" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "A service is not available right now.",
    );
    expect(note).toHaveValue("Permission by email");
  });
});
