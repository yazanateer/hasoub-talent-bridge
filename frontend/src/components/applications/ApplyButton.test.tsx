import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import { ApplyButton } from "@/components/applications/ApplyButton";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import {
  JOB,
  apiError,
  candidateApplication,
} from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  applyToJob: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

interface FakeTab {
  opener: unknown;
  location: { href: string };
  close: ReturnType<typeof vi.fn>;
}

function fakeTab(): FakeTab {
  return {
    opener: window,
    location: { href: "about:blank" },
    close: vi.fn(),
  };
}

function applied(overrides: Record<string, unknown> = {}) {
  return {
    application: candidateApplication("Interested"),
    application_link: JOB.application_link,
    job_is_open: true,
    created: true,
    ...overrides,
  };
}

let open: ReturnType<typeof vi.spyOn>;
let tab: FakeTab;

beforeEach(() => {
  tab = fakeTab();
  open = vi
    .spyOn(window, "open")
    .mockImplementation(() => tab as unknown as Window);
});

afterEach(() => {
  vi.resetAllMocks();
  open.mockRestore();
});

describe("ApplyButton", () => {
  it("has an accessible name", () => {
    renderWithProviders(<ApplyButton jobId="job-1" />);
    expect(screen.getByRole("button", { name: "Apply" })).toBeEnabled();
  });

  it("opens a blank tab on click, then navigates it after the server confirms", async () => {
    let resolve!: (value: ReturnType<typeof applied>) => void;
    api.applyToJob.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    renderWithProviders(<ApplyButton jobId="job-1" />);

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    // Synchronously, before the request finished: a blank tab, not the link.
    expect(open).toHaveBeenCalledExactlyOnceWith("about:blank", "_blank");
    expect(tab.location.href).toBe("about:blank");
    expect(
      await screen.findByRole("button", { name: "Applying..." }),
    ).toBeDisabled();
    expect(api.applyToJob).toHaveBeenCalledWith("job-1");
    expect(tab.location.href).toBe("about:blank");

    resolve(applied());

    await waitFor(() => expect(tab.location.href).toBe(JOB.application_link));
    expect(tab.opener).toBeNull();
    expect(tab.close).not.toHaveBeenCalled();
    // The candidate stays on the platform and is told what to do next.
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Your interest is recorded",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [409, "job_not_open", "This job is no longer open for new applications."],
    [
      503,
      "dependency_unavailable",
      "A service is temporarily unavailable. Try again shortly.",
    ],
    [
      403,
      "apply_not_available",
      "Applying becomes available once HasoubLabs approves your profile.",
    ],
    [404, "not_found", "This application was not found."],
  ])(
    "on a %i closes the tab, shows the message and never navigates",
    async (status, code, message) => {
      api.applyToJob.mockRejectedValue(apiError(status, code));
      renderWithProviders(<ApplyButton jobId="job-1" />);

      fireEvent.click(screen.getByRole("button", { name: "Apply" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(message);
      expect(tab.close).toHaveBeenCalledOnce();
      expect(tab.location.href).toBe("about:blank");
      expect(screen.queryByRole("link")).not.toBeInTheDocument();
      // The control is usable again.
      expect(screen.getByRole("button", { name: "Apply" })).toBeEnabled();
    },
  );

  it("falls back to a normal link when the browser blocks the tab", async () => {
    open.mockImplementation(() => null);
    api.applyToJob.mockResolvedValue(applied());
    renderWithProviders(<ApplyButton jobId="job-1" />);

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    const link = await screen.findByRole("link", {
      name: "Open the application page",
    });
    expect(link).toHaveAttribute("href", JOB.application_link);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    // The application was still recorded.
    expect(api.applyToJob).toHaveBeenCalledWith("job-1");
  });

  it.each(["javascript:alert(1)", "data:text/html,x", "/relative", ""])(
    "refuses the non-http(s) link %s",
    async (link) => {
      api.applyToJob.mockResolvedValue(applied({ application_link: link }));
      renderWithProviders(<ApplyButton jobId="job-1" />);

      fireEvent.click(screen.getByRole("button", { name: "Apply" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "This job's application link cannot be opened.",
      );
      expect(tab.close).toHaveBeenCalledOnce();
      expect(tab.location.href).toBe("about:blank");
      expect(screen.queryByRole("link")).not.toBeInTheDocument();
    },
  );

  it("does not send the candidate to a job that is no longer open", async () => {
    api.applyToJob.mockResolvedValue(
      applied({ job_is_open: false, created: false }),
    );
    renderWithProviders(<ApplyButton jobId="job-1" />);

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This job is no longer open.",
    );
    expect(tab.close).toHaveBeenCalledOnce();
    expect(tab.location.href).toBe("about:blank");
  });

  it("hides the button once applied but keeps the blocked-tab link", async () => {
    open.mockImplementation(() => null);
    api.applyToJob.mockResolvedValue(applied());
    const queryClient = new QueryClient();
    const tree = (isApplied: boolean) => (
      <QueryClientProvider client={queryClient}>
        <ApplyButton jobId="job-1" applied={isApplied} />
      </QueryClientProvider>
    );
    const { rerender } = render(tree(false));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await screen.findByRole("link", { name: "Open the application page" });

    rerender(tree(true));

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open the application page" }),
    ).toBeInTheDocument();
  });

  it("renders nothing to act on when the candidate already applied", () => {
    renderWithProviders(<ApplyButton jobId="job-1" applied />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(open).not.toHaveBeenCalled();
  });
});
