// Tests of api-router.js, the CloudFront Function on /api/* (infra-baseline 3.8;
// requirements 6.2, 6.3). Run with: node --test infra/modules/edge/functions/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// CloudFront Functions are plain scripts with a global handler, not modules.
const source = readFileSync(new URL("./api-router.js", import.meta.url), "utf8");
const handler = new Function(`${source}\nreturn handler;`)();

const run = (uri, headers = {}) => handler({ request: { method: "GET", uri, querystring: {}, headers } });
const isNotFound = (result) => result.statusCode === 404 && result.uri === undefined;

test("removes the prefix and names the Service in a header", () => {
  const request = run("/api/candidates/v1/me");
  assert.equal(request.uri, "/v1/me");
  assert.deepEqual(request.headers["x-hasoub-service"], { value: "candidates" });
});

test("routes each of the five public prefixes", () => {
  for (const service of ["identity", "candidates", "jobs", "applications", "ai"]) {
    const request = run(`/api/${service}/health/ready`);
    assert.equal(request.uri, "/health/ready");
    assert.equal(request.headers["x-hasoub-service"].value, service);
  }
});

test("a prefix alone goes to the Service's root", () => {
  assert.equal(run("/api/jobs").uri, "/");
  assert.equal(run("/api/jobs/").uri, "/");
});

test("a header sent by the viewer is replaced", () => {
  const request = run("/api/jobs/public/jobs", { "x-hasoub-service": { value: "identity" } });
  assert.equal(request.headers["x-hasoub-service"].value, "jobs");
});

test("an unknown Service is 404", () => {
  for (const uri of ["/api/admin/x", "/api/Jobs/x", "/api/", "/api", "/apix/jobs/x", "/api/identity-service/x"]) {
    assert.ok(isNotFound(run(uri)), uri);
  }
});

test("an Internal_Route is 404 (6.3)", () => {
  for (const uri of [
    "/api/candidates/internal/v1/notes",
    "/api/candidates/internal",
    "/api/jobs/internal/",
    "/api/jobs//internal/v1/jobs",
    "/api/jobs/./internal/v1/jobs",
    "/api/jobs/%69nternal/v1/jobs",
    "/api/jobs/%2Finternal/v1/jobs",
    "/api/jobs/v1/../internal/v1/jobs",
  ]) {
    assert.ok(isNotFound(run(uri)), uri);
  }
});

test("ai-matching's service-to-service paths are 404, though they are not under /internal", () => {
  for (const uri of [
    "/api/ai/parse-jobs",
    "/api/ai/parse-jobs/",
    "/api/ai/cv-versions/0b0f0d6e-4f10-4c1d-9f7a-3f5d1f1f1f1f/extraction",
    "/api/ai/erasure-requests",
    "/api/ai//erasure-requests",
    "/api/ai/./parse-jobs",
    "/api/ai/%70arse-jobs",
    "/api/ai/%63v-versions/x/extraction",
  ]) {
    assert.ok(isNotFound(run(uri)), uri);
  }
});

test("those paths are refused for ai only, and only as the first segment", () => {
  assert.equal(run("/api/candidates/parse-jobs").uri, "/parse-jobs");
  assert.equal(run("/api/ai/matches/me").uri, "/matches/me");
  assert.equal(run("/api/ai/admin/cv-versions-report").uri, "/admin/cv-versions-report");
  assert.equal(run("/api/ai/matches/parse-jobs").uri, "/matches/parse-jobs");
});

test("a path that does not decode is 404", () => {
  assert.ok(isNotFound(run("/api/jobs/%E0%A4%A")));
});

test("a route merely containing 'internal' later in the path still passes", () => {
  assert.equal(run("/api/jobs/v1/jobs/internal-tools").uri, "/v1/jobs/internal-tools");
});
