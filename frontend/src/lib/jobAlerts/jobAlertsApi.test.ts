import {
  AxiosError,
  type AxiosAdapter,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { api } from "@/lib/api";

import {
  fetchCandidateJobAlerts,
  fetchJobAlertSetting,
  isNoRecordYet,
  stopJobAlerts,
  updateJobAlertSetting,
} from "./jobAlertsApi";

let seen: InternalAxiosRequestConfig[] = [];
let status = 200;
let answer: unknown = {};
const originalAdapter = api.defaults.adapter;

const adapter: AxiosAdapter = async (config) => {
  seen.push(config);
  const response = {
    data: answer,
    status,
    statusText: String(status),
    headers: {},
    config,
  } as AxiosResponse;
  if (status >= 400) {
    throw new AxiosError("failed", "ERR_BAD_REQUEST", config, {}, response);
  }
  return response;
};

beforeEach(() => {
  seen = [];
  status = 200;
  answer = {};
  api.defaults.adapter = adapter;
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
});

describe("jobAlertsApi (job-alerts 4.1, 4.2, 6.1)", () => {
  it("reads and changes the own setting", async () => {
    answer = { enabled: true };
    expect(await fetchJobAlertSetting()).toEqual({ enabled: true });
    answer = { enabled: false };
    expect(await updateJobAlertSetting(false)).toEqual({ enabled: false });
    expect(seen.map((c) => [c.method, c.url])).toEqual([
      ["get", "/ai/candidate/job-alerts/setting"],
      ["put", "/ai/candidate/job-alerts/setting"],
    ]);
    expect(JSON.parse(seen[1].data as string)).toEqual({ enabled: false });
  });

  it("reads a candidate's alerts with the record id as one path segment", async () => {
    answer = { enabled: true, last_sent_at: null };
    await fetchCandidateJobAlerts("rec/../1");
    expect(seen[0].url).toBe("/ai/admin/job-alerts/candidates/rec%2F..%2F1");
  });

  it("posts the token and answers stopped", async () => {
    answer = { result: "stopped" };
    expect(await stopJobAlerts("abc.def")).toBe("stopped");
    expect(seen[0].method).toBe("post");
    expect(seen[0].url).toBe("/ai/job-alerts/stop");
    expect(JSON.parse(seen[0].data as string)).toEqual({ token: "abc.def" });
  });

  it.each([400, 422])("a %s answer is the neutral invalid", async (code) => {
    status = code;
    answer = { result: "invalid" };
    expect(await stopJobAlerts("bad")).toBe("invalid");
  });

  it.each([500, 503])("a %s is thrown, so the page can retry", async (code) => {
    status = code;
    await expect(stopJobAlerts("abc")).rejects.toBeInstanceOf(AxiosError);
  });

  it("tells a missing record from other failures", async () => {
    status = 404;
    const missing = await updateJobAlertSetting(true).catch((e: unknown) => e);
    expect(isNoRecordYet(missing)).toBe(true);
    status = 503;
    const down = await updateJobAlertSetting(true).catch((e: unknown) => e);
    expect(isNoRecordYet(down)).toBe(false);
  });
});
