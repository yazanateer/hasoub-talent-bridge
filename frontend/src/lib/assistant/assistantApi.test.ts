import type { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { api } from "@/lib/api";

import {
  askAssistant,
  assistantLanguage,
  fetchAssistantStatus,
} from "./assistantApi";

let seen: InternalAxiosRequestConfig[] = [];
const originalAdapter = api.defaults.adapter;

const recordRequest: AxiosAdapter = async (config) => {
  seen.push(config);
  return { data: {}, status: 200, statusText: "OK", headers: {}, config };
};

beforeEach(() => {
  seen = [];
  api.defaults.adapter = recordRequest;
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
});

describe("assistantApi (ai-help-assistant 5.1)", () => {
  it("reads the status from the AI service", async () => {
    await fetchAssistantStatus();
    expect(seen[0]?.method).toBe("get");
    expect(seen[0]?.url).toBe("/ai/assistant/status");
  });

  it("sends the Question in the body only, never in the address", async () => {
    await askAssistant({ question: "What is my status?", language: "ar" });
    const sent = seen[0]!;
    expect(sent.method).toBe("post");
    expect(sent.url).toBe("/ai/assistant/questions");
    expect(sent.params).toBeUndefined();
    expect(api.getUri(sent)).not.toContain("status%3F");
    expect(JSON.parse(sent.data as string)).toEqual({
      question: "What is my status?",
      language: "ar",
    });
  });

  it.each([
    ["en", "en"],
    ["ar", "ar"],
    ["he", "he"],
    ["he-IL", "he"],
    ["fr", "en"],
    [undefined, "en"],
  ])("asks in %s as %s", (language, expected) => {
    expect(assistantLanguage(language)).toBe(expected);
  });
});
