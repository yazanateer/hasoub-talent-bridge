import type { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { api } from "@/lib/api";

import {
  fetchCandidateMatchesAdmin,
  fetchJobRanking,
  fetchOwnMatches,
} from "./matchingApi";

let seen: InternalAxiosRequestConfig[] = [];
const originalAdapter = api.defaults.adapter;

const recordRequest: AxiosAdapter = async (config) => {
  seen.push(config);
  return { data: [], status: 200, statusText: "OK", headers: {}, config };
};

/** The query string of the last request, as it would go over the wire. */
function lastQuery(): URLSearchParams {
  const last = seen[seen.length - 1]!;
  return new URL(api.getUri(last), "http://localhost").searchParams;
}

beforeEach(() => {
  seen = [];
  api.defaults.adapter = recordRequest;
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
});

describe("matching requests carry the interface language", () => {
  it("adds lang to the candidate's own matches", async () => {
    await fetchOwnMatches("ar");
    expect(lastQuery().get("lang")).toBe("ar");
  });

  it("sets a 10 second timeout on the candidate's matches call", async () => {
    await fetchOwnMatches("en");
    expect(seen[seen.length - 1]!.timeout).toBe(10_000);
  });
  it("adds lang to the admin ranking, with and without a band", async () => {
    await fetchJobRanking("job-1", null, "he");
    expect(lastQuery().get("lang")).toBe("he");
    expect(lastQuery().has("band")).toBe(false);

    await fetchJobRanking("job-1", "Possible_Fit", "ar");
    expect(lastQuery().get("lang")).toBe("ar");
    expect(lastQuery().get("band")).toBe("Possible_Fit");
  });

  it("adds lang to the admin's per-candidate matches", async () => {
    await fetchCandidateMatchesAdmin("r1", "he");
    expect(lastQuery().get("lang")).toBe("he");
  });
});
