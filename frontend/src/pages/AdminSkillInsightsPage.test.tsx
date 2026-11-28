import { AxiosError, type AxiosResponse } from "axios";
import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as insightsApi from "@/lib/insights/insightsApi";
import type {
  CommunityInsights,
  CommunitySkill,
  CourseLink,
} from "@/lib/insights/insightsApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminSkillInsightsPage from "./AdminSkillInsightsPage";

vi.mock("@/lib/insights/insightsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof insightsApi>()),
  fetchCommunityInsights: vi.fn(),
  fetchJobsForSkill: vi.fn(),
  fetchCourseLinks: vi.fn(),
  createCourseLink: vi.fn(),
  updateCourseLink: vi.fn(),
  removeCourseLink: vi.fn(),
}));
const api = vi.mocked(insightsApi);

const shown = (value: number) => ({ value, below_threshold: false });
const hidden = { value: null, below_threshold: true };

const GO: CommunitySkill = {
  skill: "go",
  label: "Go",
  jobs_required: 3,
  jobs_nice_to_have: 1,
  candidates_required_gap: shown(12),
  candidates_any_gap: shown(14),
  candidates_have: hidden,
};
const SQL: CommunitySkill = {
  skill: "sql",
  label: "SQL",
  jobs_required: 5,
  jobs_nice_to_have: 0,
  candidates_required_gap: hidden,
  candidates_any_gap: hidden,
  candidates_have: shown(30),
};
const RUST: CommunitySkill = {
  skill: "rust",
  label: "rust",
  jobs_required: 1,
  jobs_nice_to_have: 0,
  candidates_required_gap: shown(0),
  candidates_any_gap: shown(0),
  candidates_have: shown(0),
};
const COMMUNITY: CommunityInsights = {
  skills: [GO, SQL, RUST],
  open_jobs: 7,
  eligible_candidates: 40,
  computed_at: "2026-11-28T09:30:00Z",
  updating: false,
  small_group_threshold: 5,
};
const LINK: CourseLink = {
  id: "link-1",
  skill: "go",
  title: "Go for backend developers",
  url: "https://hasoub.example.org/courses/go",
};
const URL = "https://hasoub.example.org/courses/sql";

function refusal(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error },
  } as AxiosResponse);
}

function renderPage() {
  return renderWithProviders(<AdminSkillInsightsPage />);
}

async function rows(): Promise<HTMLElement[]> {
  return screen.findAllByTestId("community-skill-row");
}

function cells(row: HTMLElement): string[] {
  return within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent ?? "");
}

function newLinkForm(): HTMLElement {
  return screen.getByTestId("course-link-form-create");
}

function field(form: HTMLElement, name: string): HTMLElement {
  return within(form).getByLabelText(new RegExp(`^${name}`));
}

function fill(form: HTMLElement, values: Record<string, string>) {
  for (const [name, value] of Object.entries(values)) {
    fireEvent.change(field(form, name), { target: { value } });
  }
}

beforeEach(async () => {
  await act(() => i18n.changeLanguage("en"));
  api.fetchCommunityInsights.mockResolvedValue(COMMUNITY);
  api.fetchCourseLinks.mockResolvedValue([LINK]);
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("AdminSkillInsightsPage: the community table", () => {
  it("shows every count as text, hidden ones as under the threshold", async () => {
    renderPage();

    const [go, sql, rust] = await rows();
    expect(cells(go!)).toEqual([
      "Go",
      "3 Show the jobs for Go",
      "1 Show the jobs for Go",
      "12",
      "14",
      "under 5",
    ]);
    expect(cells(sql!)).toEqual([
      "SQL",
      "5 Show the jobs for SQL",
      "0 Show the jobs for SQL",
      "under 5",
      "under 5",
      "30",
    ]);
    expect(cells(rust!)).toEqual([
      "rust",
      "1 Show the jobs for rust",
      "0 Show the jobs for rust",
      "0",
      "0",
      "0",
    ]);
    expect(screen.getByTestId("insights-freshness")).toHaveTextContent(
      "Open jobs: 7. Eligible candidates: 40.",
    );
    expect(
      screen.getByText(
        "Counts from 1 to 4 are hidden so that no candidate can be identified.",
      ),
    ).toBeInTheDocument();
    // No hidden value reaches the page in any form.
    expect(screen.getByTestId("community-skill-table")).not.toHaveTextContent(
      "null",
    );
  });

  it("sorts by any count, hidden counts as below the threshold", async () => {
    renderPage();
    await rows();
    const sort = screen.getByRole("combobox", { name: "Sort by" });

    fireEvent.change(sort, { target: { value: "candidates_have" } });
    expect((await rows()).map((row) => cells(row)[0])).toEqual([
      "SQL",
      "Go",
      "rust",
    ]);

    fireEvent.change(sort, { target: { value: "jobs_required" } });
    expect((await rows()).map((row) => cells(row)[0])).toEqual([
      "SQL",
      "Go",
      "rust",
    ]);

    fireEvent.change(sort, { target: { value: "candidates_required_gap" } });
    expect((await rows()).map((row) => cells(row)[0])).toEqual([
      "Go",
      "SQL",
      "rust",
    ]);
  });

  it("lists the jobs behind a job count; candidate counts cannot be selected", async () => {
    api.fetchJobsForSkill.mockResolvedValue([
      {
        job_id: "job-7",
        title: "Data Engineer",
        company_name: "Acme (invented)",
        location: null,
        remote: null,
        status: "Open",
      },
    ]);
    renderPage();
    const go = (await rows())[0]!;
    // Only the two job counts are controls in a row.
    expect(within(go).getAllByRole("button")).toHaveLength(2);

    const count = within(go).getAllByRole("button")[0]!;
    expect(count).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(count);

    const panel = await screen.findByTestId("skill-jobs");
    expect(
      within(panel).getByRole("heading", { name: "Open jobs asking for Go" }),
    ).toBeInTheDocument();
    expect(
      await within(panel).findByRole("link", { name: "Data Engineer" }),
    ).toHaveAttribute("href", "/admin/jobs/job-7");
    expect(api.fetchJobsForSkill).toHaveBeenCalledWith("go");
    expect(count).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(
      within(panel).getByRole("button", { name: "Hide the jobs for Go" }),
    );
    expect(screen.queryByTestId("skill-jobs")).not.toBeInTheDocument();
  });

  it("says when no open job asks for a skill yet", async () => {
    api.fetchCommunityInsights.mockResolvedValue({
      ...COMMUNITY,
      skills: [],
      computed_at: null,
    });
    renderPage();

    expect(
      await screen.findByTestId("community-skills-empty"),
    ).toHaveTextContent("No open job asks for a skill yet.");
    expect(screen.getByTestId("insights-freshness")).toHaveTextContent(
      "Not computed yet.",
    );
  });

  it("marks numbers being updated, and offers a retry on failure", async () => {
    api.fetchCommunityInsights
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValueOnce({ ...COMMUNITY, updating: true });
    renderPage();

    const panel = await screen.findByTestId("community-skills");
    fireEvent.click(
      await within(panel).findByRole("button", { name: "Try again" }),
    );

    expect(await screen.findByTestId("insights-updating")).toHaveTextContent(
      "These numbers are being updated.",
    );
  });
});

describe("AdminSkillInsightsPage: course links", () => {
  it("adds a link, says so, and empties the form", async () => {
    api.createCourseLink.mockResolvedValue({
      ...LINK,
      id: "link-2",
      skill: "sql",
    });
    renderPage();
    await rows();
    const form = newLinkForm();

    fill(form, { Skill: "sql", Title: "SQL basics", Address: URL });
    fireEvent.click(
      within(form).getByRole("button", { name: "Add a course link" }),
    );

    expect(await screen.findByText("Course link added.")).toBeInTheDocument();
    expect(api.createCourseLink).toHaveBeenCalledWith({
      skill: "sql",
      title: "SQL basics",
      url: URL,
    });
    await waitFor(() => expect(field(form, "Title")).toHaveValue(""));
  });

  it("checks what it can before sending", async () => {
    renderPage();
    await rows();
    const form = newLinkForm();

    fireEvent.click(
      within(form).getByRole("button", { name: "Add a course link" }),
    );
    expect(await within(form).findByText("Enter a skill.")).toBeInTheDocument();
    expect(
      within(form).getByText("The title must be 1 to 120 characters."),
    ).toBeInTheDocument();
    expect(within(form).getByText("Enter an address.")).toBeInTheDocument();

    fill(form, {
      Skill: "go",
      Title: "Go",
      Address: "http://insecure.example.org",
    });
    fireEvent.click(
      within(form).getByRole("button", { name: "Add a course link" }),
    );
    expect(
      await within(form).findByText("The address must start with https://."),
    ).toBeInTheDocument();
    expect(field(form, "Address")).toHaveAttribute("aria-invalid", "true");
    expect(api.createCourseLink).not.toHaveBeenCalled();
  });

  it.each([
    [
      refusal(422, {
        code: "invalid_course_url",
        field: "url",
        detail: { reason: "has_user_info" },
      }),
      "Address",
      "The address must not include a user name or password.",
    ],
    [
      refusal(422, { code: "unknown_skill", field: "skill" }),
      "Skill",
      "No known skill or open job has this name.",
    ],
  ])(
    "shows a server refusal next to its field and keeps the text",
    async (error, name, text) => {
      api.createCourseLink.mockRejectedValue(error);
      renderPage();
      await rows();
      const form = newLinkForm();

      fill(form, { Skill: "go", Title: "Go", Address: URL });
      fireEvent.click(
        within(form).getByRole("button", { name: "Add a course link" }),
      );

      expect(await within(form).findByText(text)).toBeInTheDocument();
      expect(field(form, name)).toHaveAttribute("aria-invalid", "true");
      expect(field(form, "Title")).toHaveValue("Go");
    },
  );

  it("explains a skill that already has the most links for the whole form", async () => {
    api.createCourseLink.mockRejectedValue(
      refusal(409, { code: "too_many_course_links", detail: { limit: 3 } }),
    );
    renderPage();
    await rows();
    const form = newLinkForm();

    fill(form, { Skill: "go", Title: "Go", Address: URL });
    fireEvent.click(
      within(form).getByRole("button", { name: "Add a course link" }),
    );

    expect(await within(form).findByRole("alert")).toHaveTextContent(
      "This skill already has 3 course links, the most allowed.",
    );
  });

  it("edits a link in place", async () => {
    api.updateCourseLink.mockResolvedValue({
      ...LINK,
      title: "Go, second edition",
    });
    renderPage();
    const list = await screen.findByTestId("course-link-list");
    expect(within(list).getByText("Go")).toBeInTheDocument();

    fireEvent.click(
      within(list).getByRole("button", {
        name: "Edit Go for backend developers",
      }),
    );
    const form = within(list).getByTestId("course-link-form-edit");
    expect(within(form).queryByLabelText(/^Skill/)).not.toBeInTheDocument();
    fill(form, { Title: "Go, second edition" });
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Course link saved.")).toBeInTheDocument();
    expect(api.updateCourseLink).toHaveBeenCalledWith("link-1", {
      title: "Go, second edition",
      url: LINK.url,
    });
    expect(api.removeCourseLink).not.toHaveBeenCalled();
  });

  it("removes a link only after a confirmation that names it", async () => {
    api.removeCourseLink.mockResolvedValue(undefined);
    renderPage();
    const list = await screen.findByTestId("course-link-list");

    fireEvent.click(
      within(list).getByRole("button", {
        name: "Remove Go for backend developers",
      }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "“Go for backend developers” will no longer be shown for Go. The change is recorded.",
    );
    expect(api.removeCourseLink).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));

    expect(await screen.findByText("Course link removed.")).toBeInTheDocument();
    expect(api.removeCourseLink).toHaveBeenCalledWith("link-1");
  });

  it("says when there are no links yet", async () => {
    api.fetchCourseLinks.mockResolvedValue([]);
    renderPage();

    expect(await screen.findByText("No course links yet.")).toBeInTheDocument();
  });
});

describe("AdminSkillInsightsPage: language and layout", () => {
  it("renders in Arabic, right to left, asking in Arabic", async () => {
    await act(() => i18n.changeLanguage("ar"));
    renderPage();

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "المهارات على مستوى المجتمع",
      }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(api.fetchCommunityInsights).toHaveBeenCalledWith("ar");
    const go = (await rows())[0]!;
    expect(cells(go)[5]).toBe("أقل من 5");
  });

  it("uses only logical direction utilities and no fixed width, so it fits 360 px", async () => {
    const { container } = renderPage();
    await rows();
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Go for backend developers" }),
    );

    const classes = [...container.querySelectorAll<HTMLElement>("[class]")].map(
      (element) => element.getAttribute("class") ?? "",
    );
    const physical =
      /(^|\s)(ml-|mr-|pl-|pr-|left-|right-|text-left|text-right|rounded-[lr]-|border-[lr](\s|$|-))/;
    const fixedWidth = /(^|\s)(min-)?w-(\[|[0-9]{2,})/;
    expect(classes.filter((value) => physical.test(value))).toEqual([]);
    expect(classes.filter((value) => fixedWidth.test(value))).toEqual([]);
    // The table scrolls inside its own region, never the page.
    expect(
      screen.getByTestId("community-skill-table").parentElement,
    ).toHaveClass("overflow-x-auto");
  });
});
