// Tests of spa-rewrite.js, the CloudFront Function on the SPA (infra-baseline 3.8).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("./spa-rewrite.js", import.meta.url), "utf8");
const handler = new Function(`${source}\nreturn handler;`)();
const run = (uri) => handler({ request: { method: "GET", uri, querystring: {}, headers: {} } }).uri;

test("a route of the SPA is served index.html", () => {
  for (const uri of ["/", "/candidates/42", "/auth/google/callback", "/jobs/"]) {
    assert.equal(run(uri), "/index.html", uri);
  }
});

test("a file keeps its path", () => {
  for (const uri of ["/assets/index-abc123.js", "/favicon.ico", "/index.html", "/locales/ar.json"]) {
    assert.equal(run(uri), uri);
  }
});
