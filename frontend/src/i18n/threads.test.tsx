import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { MessageList } from "@/components/threads/MessageList";
import { ThreadList } from "@/components/threads/ThreadList";
import { ThreadReplyForm } from "@/components/threads/ThreadReplyForm";
import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import i18n from "@/i18n";
import { renderWithProviders } from "@/test/renderWithProviders";

import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

type Tree = { [key: string]: string | Tree };

function leaves(tree: Tree, prefix = ""): Record<string, string> {
  return Object.entries(tree).reduce<Record<string, string>>(
    (all, [key, value]) =>
      typeof value === "string"
        ? { ...all, [`${prefix}${key}`]: value }
        : { ...all, ...leaves(value, `${prefix}${key}.`) },
    {},
  );
}

// Thread screens' sources, read as text (no Node APIs in the app tsconfig).
const SOURCES = import.meta.glob<string>(
  ["../components/threads/*.tsx", "../pages/*Thread*.tsx", "!**/*.test.tsx"],
  { query: "?raw", import: "default", eager: true },
);

function threadSources(): string[] {
  return Object.values(SOURCES);
}

afterEach(async () => {
  await act(() => i18n.changeLanguage("en"));
});

describe("threads i18n (threads 24.1)", () => {
  const english = leaves((en as Tree).threads as Tree, "threads.");

  it.each([
    ["ar", ar],
    ["he", he],
  ])("%s has every threads.* key, translated and non-empty", (_, locale) => {
    const other = leaves((locale as Tree).threads as Tree, "threads.");
    expect(Object.keys(other).sort()).toEqual(Object.keys(english).sort());
    for (const value of Object.values(other)) expect(value.trim()).not.toBe("");
  });

  it("references only keys that exist", () => {
    const used = new Set<string>();
    for (const source of threadSources()) {
      for (const match of source.matchAll(/"(threads\.[A-Za-z.]+)"/g)) {
        used.add(match[1]);
      }
    }
    expect(threadSources().length).toBeGreaterThan(10);
    expect(used.size).toBeGreaterThan(10);
    for (const key of used) expect(english).toHaveProperty([key]);
  });

  it("falls back to English, never the raw key", async () => {
    i18n.addResource(
      "en",
      "translation",
      "threads.fallbackProbe",
      "English text",
    );
    await act(() => i18n.changeLanguage("ar"));
    expect(i18n.t("threads.fallbackProbe")).toBe("English text");
  });

  it("uses logical, mirror-safe layout utilities only (24.2)", () => {
    for (const source of threadSources()) {
      expect(source).not.toMatch(
        /\b(text-left|text-right|ml-\d|mr-\d|pl-\d|pr-\d)\b/,
      );
    }
  });
});

describe("thread screens per direction (threads 24.2, 24.3)", () => {
  it.each([
    ["en", "ltr"],
    ["ar", "rtl"],
    ["he", "rtl"],
  ])(
    "sets dir=%s on the document and keeps bodies dir=auto",
    async (lang, dir) => {
      await act(() => i18n.changeLanguage(lang));
      renderWithProviders(
        <>
          <ThreadList
            threads={[
              {
                id: "t",
                subject: "مرحبا hello",
                created_at: "2026-11-19T10:00:00Z",
                last_message_at: "2026-11-19T10:00:00Z",
                message_count: 1,
              },
            ]}
            isLoading={false}
            isError={false}
            onRetry={() => {}}
            threadPath={(id) => id}
          />
          <MessageList
            messages={[
              {
                id: "m",
                position: 1,
                author_label: "Candidate",
                body: "שלום and English",
                created_at: "2026-11-19T10:00:00Z",
              },
            ]}
          />
          <ThreadStartForm id="s" onSubmit={async () => {}} />
          <ThreadReplyForm id="r" onSubmit={async () => {}} />
        </>,
      );
      expect(document.documentElement.dir).toBe(dir);
      expect(screen.getByText("שלום and English")).toHaveAttribute(
        "dir",
        "auto",
      );
      expect(screen.getByText("مرحبا hello")).toHaveAttribute("dir", "auto");
      for (const field of document.querySelectorAll("input, textarea")) {
        expect(field).toHaveAttribute("dir", "auto");
      }
    },
  );
});
