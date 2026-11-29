import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import { useState } from "react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  onTestFinished,
  vi,
} from "vitest";

import { AssistantButton } from "@/components/assistant/AssistantButton";
import i18n from "@/i18n";
import * as assistantApi from "@/lib/assistant/assistantApi";
import type { AssistantAnswer } from "@/lib/assistant/assistantApi";
import { ROLES, type Role } from "@/lib/auth/authApi";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/assistant/assistantApi", async (importOriginal) => ({
  ...(await importOriginal<typeof assistantApi>()),
  fetchAssistantStatus: vi.fn(),
  askAssistant: vi.fn(),
}));
const api = vi.mocked(assistantApi);

const STATUS = {
  enabled: true,
  daily_limit: 20,
  question_max_chars: 40,
  remaining_today: 20,
};

function answer(text: string, extra: Partial<AssistantAnswer> = {}) {
  return {
    text,
    sources: [],
    grounded: true,
    remaining_today: 19,
    ...extra,
  } satisfies AssistantAnswer;
}

function refusal(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error },
  } as AxiosResponse);
}

async function openPanel(role: Role = "Candidate", status = STATUS) {
  api.fetchAssistantStatus.mockResolvedValue(status);
  const view = renderWithProviders(<AssistantButton role={role} />);
  const button = await screen.findByTestId("assistant-button");
  fireEvent.click(button);
  const panel = await screen.findByRole("dialog", { name: "Assistant" });
  return { ...view, button, panel };
}

const input = () => screen.getByLabelText("Your question");
const send = () => screen.getByRole("button", { name: "Send" });

async function ask(text: string) {
  fireEvent.change(input(), { target: { value: text } });
  // A real click moves focus to the button, which then disables itself.
  send().focus();
  fireEvent.click(send());
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});

afterEach(() => vi.resetAllMocks());

describe("AssistantButton (ai-help-assistant 1.1, 5.5, 8.2)", () => {
  it("opens a labelled panel, focuses the question box and gives focus back", async () => {
    const { button, panel } = await openPanel();
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(
      within(panel).getByText(/never makes changes for you/),
    ).toBeInTheDocument();
    await waitFor(() => expect(input()).toHaveFocus());

    fireEvent.keyDown(panel, { key: "Escape" });

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(button).toHaveFocus());
  });

  it("is hidden when the Assistant is switched off", async () => {
    api.fetchAssistantStatus.mockResolvedValue({ ...STATUS, enabled: false });
    renderWithProviders(<AssistantButton role="Candidate" />);
    await waitFor(() => expect(api.fetchAssistantStatus).toHaveBeenCalled());
    await act(() => Promise.resolve());
    expect(screen.queryByTestId("assistant-button")).not.toBeInTheDocument();
  });

  it("is hidden when its status cannot be read", async () => {
    api.fetchAssistantStatus.mockRejectedValue(refusal(503, {}));
    renderWithProviders(<AssistantButton role="Candidate" />);
    await waitFor(() => expect(api.fetchAssistantStatus).toHaveBeenCalled());
    await act(() => Promise.resolve());
    expect(screen.queryByTestId("assistant-button")).not.toBeInTheDocument();
  });

  it("keeps the conversation when the panel is closed and opened again", async () => {
    api.askAssistant.mockResolvedValue(answer("Status: Registered."));
    const { button, panel } = await openPanel();
    await ask("What is my status?");
    await screen.findByText("Status: Registered.");

    fireEvent.keyDown(panel, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    fireEvent.click(button);

    expect(await screen.findByText("Status: Registered.")).toBeInTheDocument();
  });

  it("starts empty for another account", async () => {
    api.askAssistant.mockResolvedValue(answer("Status: Registered."));
    // The shell keys the button by account: signing out and in as someone else
    // mounts a new one (6.1).
    function Harness() {
      const [account, setAccount] = useState("acc-1");
      return (
        <>
          <button type="button" onClick={() => setAccount("acc-2")}>
            next account
          </button>
          <AssistantButton key={account} role="Candidate" />
        </>
      );
    }
    api.fetchAssistantStatus.mockResolvedValue(STATUS);
    renderWithProviders(<Harness />);
    fireEvent.click(await screen.findByTestId("assistant-button"));
    const panel = await screen.findByRole("dialog");
    await ask("What is my status?");
    await screen.findByText("Status: Registered.");
    fireEvent.keyDown(panel, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "next account" }));
    fireEvent.click(await screen.findByTestId("assistant-button"));
    await screen.findByRole("dialog");

    expect(screen.queryByText("Status: Registered.")).not.toBeInTheDocument();
    expect(screen.getByTestId("assistant-examples")).toBeInTheDocument();
  });
});

describe("AssistantPanel (ai-help-assistant 5.4)", () => {
  it.each(ROLES)(
    "offers the %s example Questions while empty",
    async (role) => {
      await openPanel(role);
      const examples = within(screen.getByTestId("assistant-examples"));
      const expected = ["q1", "q2", "q3", "q4"].map((key) =>
        i18n.t(`assistant.examples.${role}.${key}`),
      );
      expect(examples.getAllByRole("button").map((b) => b.textContent)).toEqual(
        expected,
      );

      fireEvent.click(examples.getByRole("button", { name: expected[1] }));

      expect(input()).toHaveValue(expected[1]);
      expect(input()).toHaveFocus();
      expect(api.askAssistant).not.toHaveBeenCalled(); // choosing is not asking
    },
  );

  it("counts characters, caps them and refuses an empty Question", async () => {
    await openPanel();
    expect(input()).toHaveAttribute("maxLength", "40");
    expect(screen.getByText("0 of 40 characters")).toBeInTheDocument();
    expect(send()).toBeDisabled();

    fireEvent.change(input(), { target: { value: "   " } });
    expect(send()).toBeDisabled();

    fireEvent.change(input(), { target: { value: "Hello" } });
    expect(screen.getByText("5 of 40 characters")).toBeInTheDocument();
    expect(input()).toHaveAccessibleDescription("5 of 40 characters");
    expect(send()).toBeEnabled();
  });

  it("sends in the interface language and announces the wait", async () => {
    await i18n.changeLanguage("ar");
    let finish: (value: AssistantAnswer) => void = () => {};
    api.askAssistant.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    api.fetchAssistantStatus.mockResolvedValue(STATUS);
    renderWithProviders(<AssistantButton role="Candidate" />);
    fireEvent.click(await screen.findByTestId("assistant-button"));
    await screen.findByRole("dialog");
    fireEvent.change(screen.getByLabelText(i18n.t("assistant.inputLabel")), {
      target: { value: "  ما هي حالتي؟  " },
    });
    fireEvent.click(
      screen.getByRole("button", { name: i18n.t("assistant.send") }),
    );

    await waitFor(() =>
      expect(api.askAssistant).toHaveBeenCalledWith(
        { question: "ما هي حالتي؟", language: "ar" },
        expect.anything(),
      ),
    );
    const pending = i18n.t("assistant.pending");
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(pending),
    );
    const button = screen.getByRole("button", { name: pending });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");

    await act(async () => finish(answer("الحالة: مسجّل.")));
    await screen.findByText("الحالة: مسجّل.");
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("shows Questions and Answers in order, with links and the new count", async () => {
    api.askAssistant
      .mockResolvedValueOnce(
        answer("Your status is Registered.", {
          sources: [
            {
              label_key: "assistant.sources.home",
              label_args: {},
              path: "/home",
            },
          ],
        }),
      )
      .mockResolvedValueOnce(
        answer("Backend Engineer is Recommended for you.", {
          remaining_today: 18,
          sources: [
            {
              label_key: "assistant.sources.candidate_job",
              label_args: { name: "Backend Engineer" },
              path: "/candidate/jobs/job-1",
            },
          ],
        }),
      );
    await openPanel();
    await ask("What is my status?");
    await screen.findByText("Your status is Registered.");
    await waitFor(() => expect(input()).toHaveValue(""));
    await waitFor(() => expect(input()).toHaveFocus());
    await ask("Which jobs match me?");
    await screen.findByText("Backend Engineer is Recommended for you.");

    const turns = within(screen.getByTestId("assistant-turns")).getAllByRole(
      "listitem",
    );
    const items = turns.filter((item) => item.parentElement?.tagName === "OL");
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringMatching(/What is my status\?.*Your status is Registered/),
      expect.stringMatching(
        /Which jobs match me\?.*Backend Engineer is Recommended/,
      ),
    ]);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute(
      "href",
      "/home",
    );
    const job = screen.getByRole("link", { name: /Job: .*Backend Engineer/ });
    expect(job).toHaveAttribute("href", "/candidate/jobs/job-1");
    expect(job.textContent).toBe("Job: ⁨Backend Engineer⁩");
    expect(screen.getByTestId("assistant-remaining")).toHaveTextContent(
      "Questions left today: 18",
    );
    // Answers keep their own direction inside the page's.
    expect(screen.getByText("Your status is Registered.")).toHaveAttribute(
      "dir",
      "auto",
    );
  });

  it("closes the panel when a source link is followed", async () => {
    api.askAssistant.mockResolvedValue(
      answer("See your home page.", {
        sources: [
          {
            label_key: "assistant.sources.home",
            label_args: {},
            path: "/home",
          },
        ],
      }),
    );
    await openPanel();
    await ask("Where do I start?");
    fireEvent.click(await screen.findByRole("link", { name: "Home" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("says when the Asker can ask again at the daily limit, on the platform's clock", async () => {
    // Whatever the device's zone, the renewal time is read in Asia/Jerusalem.
    const zone = process.env.TZ;
    process.env.TZ = "UTC";
    onTestFinished(() => {
      process.env.TZ = zone;
    });
    api.askAssistant.mockRejectedValue(
      refusal(429, {
        code: "daily_limit_reached",
        detail: { retry_after: "2026-11-30T00:00:00+02:00" },
      }),
    );
    await openPanel();
    await ask("Hello");

    const alert = await screen.findByTestId("assistant-error");
    expect(alert).toHaveTextContent(
      /You have used all of today's questions\. You can ask again at .*12:00/,
    );
    expect(within(alert).queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByTestId("assistant-remaining")).toHaveTextContent(
      "Questions left today: 0",
    );
    expect(send()).toBeDisabled();
  });

  it("says tomorrow when the limit comes without a time", async () => {
    api.askAssistant.mockRejectedValue(
      refusal(429, { code: "daily_limit_reached" }),
    );
    await openPanel();
    await ask("Hello");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent(
      "You can ask again tomorrow.",
    );
  });

  it("offers a retry that sends the same Question, and shows no code", async () => {
    api.askAssistant
      .mockRejectedValueOnce(refusal(503, { code: "assistant_unavailable" }))
      .mockResolvedValueOnce(answer("Status: Registered."));
    await openPanel();
    await ask("What is my status?");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "The assistant could not answer right now. Please try again.",
    );
    expect(alert).not.toHaveTextContent(/assistant_unavailable|503/);
    expect(input()).toHaveValue("What is my status?"); // kept for the retry

    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));

    await screen.findByText("Status: Registered.");
    expect(api.askAssistant).toHaveBeenLastCalledWith(
      { question: "What is my status?", language: "en" },
      expect.anything(),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("hides itself once it answers that it is switched off", async () => {
    api.askAssistant.mockRejectedValue(
      refusal(404, { code: "assistant_disabled" }),
    );
    await openPanel();
    await ask("Hello");
    await waitFor(() =>
      expect(screen.queryByTestId("assistant-button")).not.toBeInTheDocument(),
    );
  });

  it("writes nothing to browser storage", async () => {
    const local = vi.spyOn(Storage.prototype, "setItem");
    api.askAssistant.mockResolvedValue(answer("Status: Registered."));
    await openPanel();
    await ask("What is my status?");
    await screen.findByText("Status: Registered.");
    expect(local).not.toHaveBeenCalled();
    local.mockRestore();
  });

  it("opens at the inline end and reads right to left in Hebrew", async () => {
    await i18n.changeLanguage("he");
    api.fetchAssistantStatus.mockResolvedValue(STATUS);
    renderWithProviders(<AssistantButton role="Referrer" />);
    fireEvent.click(await screen.findByTestId("assistant-button"));
    const panel = await screen.findByRole("dialog", {
      name: i18n.t("assistant.title"),
    });
    expect(document.documentElement.dir).toBe("rtl");
    // "right" is the logical inline end: end-0 sits on the left in RTL.
    expect(panel).toHaveAttribute("data-side", "right");
    expect(panel.className).toMatch(/\bdata-\[side=right\]:end-0\b/);
    expect(panel.className).not.toMatch(/\b(left|right)-0\b/);
    // Full width on phones, a reading width from sm up.
    expect(panel.className).toMatch(/data-\[side=right\]:w-full/);
    expect(panel.className).toMatch(/data-\[side=right\]:sm:max-w-md/);
    expect(
      screen.getByRole("button", {
        name: i18n.t("assistant.examples.Referrer.q1"),
      }),
    ).toBeInTheDocument();
  });
});
