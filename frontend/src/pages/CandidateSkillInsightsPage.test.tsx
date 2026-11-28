import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as insightsApi from "@/lib/insights/insightsApi";
import type { SkillGap, SkillInsights } from "@/lib/insights/insightsApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateSkillInsightsPage from "./CandidateSkillInsightsPage";

vi.mock("@/lib/insights/insightsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof insightsApi>()),
  fetchOwnInsights: vi.fn(),
}));
const api = vi.mocked(insightsApi);

const JOB_A = {
  job_id: "job-a",
  title: "Backend Engineer",
  company_name: "Acme (invented)",
  location: "Haifa",
  remote: "hybrid",
  status: "Open",
};
const JOB_B = { ...JOB_A, job_id: "job-b", title: "مطوّر واجهات خلفية" };

const GO: SkillGap = {
  skill: "go",
  label: "Go",
  required_jobs: 2,
  nice_to_have_jobs: 1,
  band_lift: 1,
  jobs: [
    {
      job: JOB_A,
      severity: "required",
      score: 61,
      band: "Possible_Fit",
      band_if_shown: "Recommended",
    },
    {
      job: JOB_B,
      severity: "nice_to_have",
      score: 44,
      band: "Stretch",
      band_if_shown: "Stretch",
    },
  ],
  course_links: [
    {
      id: "link-1",
      skill: "go",
      title: "Go for backend developers",
      url: "https://hasoub.example.org/courses/go",
    },
  ],
};
const RUST: SkillGap = {
  skill: "rust",
  label: "rust",
  required_jobs: 0,
  nice_to_have_jobs: 1,
  band_lift: null,
  jobs: [
    {
      job: JOB_B,
      severity: "nice_to_have",
      score: 44,
      band: "Stretch",
      band_if_shown: null,
    },
  ],
  course_links: [],
};

function insights(overrides: Partial<SkillInsights> = {}): SkillInsights {
  return {
    status: "ok",
    skills: [GO, RUST],
    open_jobs: 2,
    computed_at: "2026-11-28T09:30:00Z",
    updating: false,
    ...overrides,
  };
}

function renderPage() {
  return renderWithProviders(<CandidateSkillInsightsPage />);
}

beforeEach(async () => {
  await act(() => i18n.changeLanguage("en"));
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("CandidateSkillInsightsPage", () => {
  it("lists the gaps in the server's order with every count as text", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    const rows = await screen.findAllByTestId("skill-gap");
    expect(
      rows.map(
        (row) => within(row).getByRole("heading", { level: 3 }).textContent,
      ),
    ).toEqual(["Go", "rust"]);
    const go = rows[0]!;
    expect(within(go).getByTestId("required-jobs")).toHaveTextContent(
      "Jobs that require it: 2",
    );
    expect(within(go).getByTestId("nice-to-have-jobs")).toHaveTextContent(
      "Jobs where it is a plus: 1",
    );
    expect(within(go).getByTestId("band-lift")).toHaveTextContent(
      "Estimate: jobs that would move to a higher band: 1",
    );
    expect(screen.getByTestId("insights-freshness")).toHaveTextContent(
      "Open jobs counted: 2",
    );
    expect(screen.getByTestId("insights-freshness")).toHaveTextContent(
      "Last computed:",
    );
    expect(api.fetchOwnInsights).toHaveBeenCalledWith("en");
  });

  it("shows the jobs behind a skill with score, band and the band with the skill", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    const go = (await screen.findAllByTestId("skill-gap"))[0]!;
    const toggle = within(go).getByRole("button", {
      name: "Show the jobs for Go",
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(within(go).queryAllByTestId("skill-gap-job")).toHaveLength(0);

    fireEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveAccessibleName("Hide the jobs for Go");
    const jobs = within(go).getAllByTestId("skill-gap-job");
    expect(jobs).toHaveLength(2);
    const first = jobs[0]!;
    expect(
      within(first).getByRole("link", { name: "Backend Engineer" }),
    ).toHaveAttribute("href", "/candidate/jobs/job-a");
    expect(first).toHaveTextContent("Required");
    expect(first).toHaveTextContent("Your score: 61 / 100");
    expect(within(first).getByTestId("band-badge")).toHaveTextContent(
      "Possible fit",
    );
    expect(within(first).getByTestId("band-if-shown")).toHaveTextContent(
      "With this skill shown: Recommended",
    );
    // A job title in another script keeps its own direction.
    expect(within(jobs[1]!).getByText("مطوّر واجهات خلفية")).toHaveAttribute(
      "dir",
      "auto",
    );
  });

  it("says when an estimate is not available and still shows the counts", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    const rust = (await screen.findAllByTestId("skill-gap"))[1]!;
    expect(within(rust).getByTestId("band-lift")).toHaveTextContent(
      "Estimate not available for this skill",
    );
    expect(within(rust).getByTestId("nice-to-have-jobs")).toHaveTextContent(
      "Jobs where it is a plus: 1",
    );
    fireEvent.click(within(rust).getByRole("button"));
    expect(within(rust).getByTestId("band-if-shown")).toHaveTextContent(
      "With this skill shown: not available",
    );
  });

  it("shows a skill's courses as links, and nothing for a skill without", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    const [go, rust] = await screen.findAllByTestId("skill-gap");
    const course = within(go!).getByRole("link", {
      name: "Go for backend developers",
    });
    expect(course).toHaveAttribute(
      "href",
      "https://hasoub.example.org/courses/go",
    );
    expect(course).toHaveAttribute("target", "_blank");
    expect(course).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(rust!).queryByTestId("course-links")).not.toBeInTheDocument();
  });

  it("keeps applying open: no warning, no block, and says so", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    await screen.findAllByTestId("skill-gap");
    const note = screen.getByRole("note");
    expect(note).toHaveTextContent(
      "Add a skill to your CV only after you have real experience with it",
    );
    expect(note).toHaveTextContent(
      "You can apply to any job, whatever your score.",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    for (const button of screen.getAllByRole("button")) {
      expect(button).toBeEnabled();
    }
  });

  it("says when the open jobs show no missing skill, with no empty list", async () => {
    api.fetchOwnInsights.mockResolvedValue(
      insights({ skills: [], computed_at: null }),
    );
    renderPage();

    expect(await screen.findByTestId("skill-gaps-empty")).toHaveTextContent(
      "The open jobs show no missing skills for your profile.",
    );
    expect(screen.queryByTestId("skill-gap-list")).not.toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    expect(screen.getByTestId("insights-freshness")).toHaveTextContent(
      "Open jobs counted: 2",
    );
  });

  it("marks results being updated", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights({ updating: true }));
    renderPage();

    expect(await screen.findByTestId("insights-updating")).toHaveTextContent(
      "Some of these results are being updated.",
    );
  });

  it("explains that insights wait for approval", async () => {
    api.fetchOwnInsights.mockResolvedValue({ status: "not_approved" });
    renderPage();

    expect(await screen.findByTestId("not-approved")).toHaveTextContent(
      "Your skill insights appear here once HasoubLabs has approved your registration.",
    );
    expect(screen.queryByTestId("skill-gap")).not.toBeInTheDocument();
  });

  it("sends a Candidate without a confirmed CV to the CV page", async () => {
    api.fetchOwnInsights.mockResolvedValue({ status: "cv_not_confirmed" });
    renderPage();

    const panel = await screen.findByTestId("cv-not-confirmed");
    expect(
      within(panel).getByRole("link", { name: "Go to your CV" }),
    ).toHaveAttribute("href", "/candidate/cv");
    expect(screen.queryByTestId("skill-gap")).not.toBeInTheDocument();
  });

  it("offers a retry when the request fails", async () => {
    api.fetchOwnInsights.mockRejectedValueOnce(new Error("down"));
    api.fetchOwnInsights.mockResolvedValueOnce(insights());
    renderPage();

    const alert = await screen.findByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));

    expect(await screen.findAllByTestId("skill-gap")).toHaveLength(2);
  });

  it("renders in Arabic, right to left, asking in Arabic", async () => {
    await act(() => i18n.changeLanguage("ar"));
    api.fetchOwnInsights.mockResolvedValue(insights());
    renderPage();

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "مهارات تتعلّمها تاليًا",
      }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(api.fetchOwnInsights).toHaveBeenCalledWith("ar");
    const go = (await screen.findAllByTestId("skill-gap"))[0]!;
    expect(within(go).getByTestId("required-jobs")).toHaveTextContent(
      "وظائف تطلبها كشرط: 2",
    );
  });

  it("uses only logical direction utilities and no fixed width, so it fits 360 px", async () => {
    api.fetchOwnInsights.mockResolvedValue(insights());
    const { container } = renderPage();
    const go = (await screen.findAllByTestId("skill-gap"))[0]!;
    fireEvent.click(within(go).getByRole("button"));

    const classes = [...container.querySelectorAll<HTMLElement>("[class]")].map(
      (element) => element.getAttribute("class") ?? "",
    );
    const physical =
      /(^|\s)(ml-|mr-|pl-|pr-|left-|right-|text-left|text-right|rounded-[lr]-|border-[lr](\s|$|-))/;
    const fixedWidth = /(^|\s)(min-)?w-(\[|[0-9]{2,})/;
    expect(classes.filter((value) => physical.test(value))).toEqual([]);
    expect(classes.filter((value) => fixedWidth.test(value))).toEqual([]);
    // Rows that hold several items wrap instead of overflowing.
    for (const row of container.querySelectorAll<HTMLElement>(
      ".flex:not(.flex-col)",
    )) {
      // An icon beside its text is one unit; other multi-item rows must wrap.
      const iconFirst = row.firstElementChild?.tagName.toLowerCase() === "svg";
      if (row.children.length > 1 && row.tagName !== "A" && !iconFirst) {
        expect(row.className, row.outerHTML.slice(0, 80)).toMatch(
          /flex-wrap|inline-flex/,
        );
      }
    }
  });
});
