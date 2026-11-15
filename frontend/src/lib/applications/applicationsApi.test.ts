import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import {
  applyToJob,
  fetchAdminApplications,
  fetchOwnApplicationForJob,
  overrideApplicationStatus,
  reportOwnStatus,
} from "@/lib/applications/applicationsApi";
import {
  JOB,
  adminDetail,
  adminItem,
  apiError,
  candidateApplication,
} from "@/test/applicationFixtures";

const get = vi.spyOn(api, "get");
const post = vi.spyOn(api, "post");

afterEach(() => {
  get.mockReset();
  post.mockReset();
});

describe("applicationsApi", () => {
  it("applies through the public applications prefix with the job id only", async () => {
    post.mockResolvedValue({
      data: {
        application: candidateApplication(),
        application_link: JOB.application_link,
        job_is_open: true,
        created: true,
      },
    });
    const result = await applyToJob("job-1");
    expect(post).toHaveBeenCalledWith("/applications/candidate/applications", {
      job_id: "job-1",
    });
    expect(result.created).toBe(true);
  });

  it("returns null for a 404 on by-job and rethrows anything else", async () => {
    get.mockRejectedValueOnce(apiError(404, "not_found"));
    await expect(fetchOwnApplicationForJob("job-1")).resolves.toBeNull();
    expect(get).toHaveBeenCalledWith(
      "/applications/candidate/applications/by-job/job-1",
    );
    get.mockRejectedValueOnce(apiError(503, "dependency_unavailable"));
    await expect(fetchOwnApplicationForJob("job-1")).rejects.toBeTruthy();
  });

  it("sends only the status on a self-report and an override", async () => {
    post.mockResolvedValueOnce({ data: candidateApplication("Submitted") });
    await reportOwnStatus("app-1", "Submitted");
    expect(post).toHaveBeenLastCalledWith(
      "/applications/candidate/applications/app-1/status",
      { status: "Submitted" },
    );
    post.mockResolvedValueOnce({ data: adminDetail({ status: "Hired" }) });
    await overrideApplicationStatus("app-1", "Hired");
    expect(post).toHaveBeenLastCalledWith(
      "/applications/admin/applications/app-1/override",
      { status: "Hired" },
    );
  });

  it("sends only the filters that are set", async () => {
    get.mockResolvedValue({
      data: { items: [adminItem()], next_cursor: null, active_count: 1 },
    });
    await fetchAdminApplications({}, null);
    expect(get).toHaveBeenLastCalledWith("/applications/admin/applications", {
      params: {},
    });
    await fetchAdminApplications(
      { status: "Stale", job_id: "job-9", needs_attention: true },
      "c1",
    );
    expect(get).toHaveBeenLastCalledWith("/applications/admin/applications", {
      params: {
        status: "Stale",
        job_id: "job-9",
        needs_attention: true,
        cursor: "c1",
      },
    });
  });

  it("rejects a response that does not match the contract", async () => {
    post.mockResolvedValue({
      data: { ...candidateApplication(), status: "Ghosted" },
    });
    await expect(reportOwnStatus("app-1", "Submitted")).rejects.toBeTruthy();
  });
});
