import {
  AxiosError,
  type AxiosAdapter,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { api } from "@/lib/api";
import { isNotConfirmed } from "@/lib/matching/matchingApi";

import {
  courseLinkErrorOf,
  createCourseLink,
  fetchCommunityInsights,
  fetchCourseLinks,
  fetchJobsForSkill,
  fetchOwnInsights,
  isNotApproved,
  removeCourseLink,
  updateCourseLink,
} from "./insightsApi";

let seen: InternalAxiosRequestConfig[] = [];
let answer: unknown = {};
const originalAdapter = api.defaults.adapter;

const recordRequest: AxiosAdapter = async (config) => {
  seen.push(config);
  return { data: answer, status: 200, statusText: "OK", headers: {}, config };
};

/** The last request as it would go over the wire. */
function last() {
  const config = seen[seen.length - 1]!;
  const url = new URL(api.getUri(config), "http://localhost");
  return {
    method: config.method,
    path: url.pathname,
    query: url.searchParams,
    body:
      typeof config.data === "string" ? JSON.parse(config.data) : config.data,
  };
}

function refusal(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error },
  } as AxiosResponse);
}

beforeEach(() => {
  seen = [];
  answer = {};
  api.defaults.adapter = recordRequest;
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
});

describe("the Candidate's own insights", () => {
  it("are asked for in the interface language", async () => {
    answer = {
      status: "ok",
      skills: [],
      open_jobs: 0,
      computed_at: null,
      updating: false,
    };

    const insights = await fetchOwnInsights("ar");

    expect(last()).toMatchObject({
      method: "get",
      path: "/api/ai/insights/me",
    });
    expect(last().query.get("lang")).toBe("ar");
    expect(insights).toEqual(answer);
    expect(isNotApproved(insights) || isNotConfirmed(insights)).toBe(false);
  });

  it("can be not approved", async () => {
    answer = { status: "not_approved" };

    const insights = await fetchOwnInsights("en");

    expect(isNotApproved(insights)).toBe(true);
    expect(isNotConfirmed(insights)).toBe(false);
  });

  it("can wait for a confirmed CV", async () => {
    answer = { status: "cv_not_confirmed" };

    const insights = await fetchOwnInsights("he");

    expect(isNotConfirmed(insights)).toBe(true);
    expect(isNotApproved(insights)).toBe(false);
  });

  it("only an object with that status is not approved", () => {
    expect(isNotApproved(null)).toBe(false);
    expect(isNotApproved([])).toBe(false);
    expect(isNotApproved({ status: "ok" })).toBe(false);
    expect(isNotApproved("not_approved")).toBe(false);
  });
});

describe("HL_Admin's community insights", () => {
  it("are asked for in the interface language", async () => {
    await fetchCommunityInsights("he");

    expect(last()).toMatchObject({
      method: "get",
      path: "/api/ai/admin/insights/skills",
    });
    expect(last().query.get("lang")).toBe("he");
  });

  it.each([
    ["go", "/api/ai/admin/insights/skills/go/jobs"],
    ["ci/cd", "/api/ai/admin/insights/skills/ci%2Fcd/jobs"],
    ["c#", "/api/ai/admin/insights/skills/c%23/jobs"],
    [
      "machine learning",
      "/api/ai/admin/insights/skills/machine%20learning/jobs",
    ],
  ])("list the jobs of %s with the token kept whole", async (skill, path) => {
    answer = [];

    await fetchJobsForSkill(skill);

    expect(last()).toMatchObject({ method: "get", path });
  });
});

describe("course links", () => {
  it("are listed", async () => {
    answer = [];
    await fetchCourseLinks();
    expect(last()).toMatchObject({
      method: "get",
      path: "/api/ai/admin/insights/course-links",
    });
  });

  it("are created with skill, title and address", async () => {
    const input = { skill: "go", title: "Go", url: "https://example.org/go" };

    await createCourseLink(input);

    expect(last()).toMatchObject({
      method: "post",
      path: "/api/ai/admin/insights/course-links",
      body: input,
    });
  });

  it("are changed by title and address only", async () => {
    const update = { title: "Go 2", url: "https://example.org/go2" };

    await updateCourseLink("link-1", update);

    expect(last()).toMatchObject({
      method: "put",
      path: "/api/ai/admin/insights/course-links/link-1",
      body: update,
    });
  });

  it("are removed", async () => {
    await removeCourseLink("link-1");
    expect(last()).toMatchObject({
      method: "delete",
      path: "/api/ai/admin/insights/course-links/link-1",
    });
  });
});

describe("courseLinkErrorOf", () => {
  it("reads why an address was refused", () => {
    const error = refusal(422, {
      code: "invalid_course_url",
      message: "The course address must start with https://.",
      field: "url",
      detail: { reason: "not_https" },
    });

    expect(courseLinkErrorOf(error)).toEqual({
      code: "invalid_course_url",
      field: "url",
      reason: "not_https",
    });
  });

  it("reads the limit of a skill that has the most links", () => {
    const error = refusal(409, {
      code: "too_many_course_links",
      message: "...",
      detail: { limit: 3 },
    });

    expect(courseLinkErrorOf(error)).toEqual({
      code: "too_many_course_links",
      limit: 3,
    });
  });

  it("reads an unknown skill and a title refusal with their fields", () => {
    expect(
      courseLinkErrorOf(
        refusal(422, { code: "unknown_skill", field: "skill" }),
      ),
    ).toEqual({ code: "unknown_skill", field: "skill" });
    expect(
      courseLinkErrorOf(
        refusal(422, { code: "validation_error", field: "title" }),
      ),
    ).toEqual({ code: "validation_error", field: "title" });
  });

  it("ignores a reason it does not know", () => {
    const error = refusal(422, {
      code: "invalid_course_url",
      detail: { reason: "something_new" },
    });

    expect(courseLinkErrorOf(error)).toEqual({ code: "invalid_course_url" });
  });

  it("is undefined for anything that is not an envelope", () => {
    expect(courseLinkErrorOf(new Error("boom"))).toBeUndefined();
    expect(courseLinkErrorOf(refusal(500, {}))).toBeUndefined();
    expect(
      courseLinkErrorOf(
        new AxiosError("network", "ERR_NETWORK", undefined, {}, undefined),
      ),
    ).toBeUndefined();
  });
});
