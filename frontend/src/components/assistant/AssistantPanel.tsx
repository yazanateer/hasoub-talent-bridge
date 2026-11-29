import {
  type FormEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { textareaClass } from "@/components/scheduling/styles";
import { Button } from "@/components/ui/button";
import { SheetDescription, SheetTitle } from "@/components/ui/sheet";
import {
  type AssistantAnswer,
  type AssistantStatus,
  assistantLanguage,
} from "@/lib/assistant/assistantApi";
import { assistantErrorMessage } from "@/lib/assistant/errors";
import { useAskAssistant } from "@/lib/assistant/useAskAssistant";
import type { Role } from "@/lib/auth/authApi";

/** One Question and its Answer, kept for this session only (6.1). */
export interface AssistantTurn {
  question: string;
  answer: AssistantAnswer;
}

const EXAMPLE_KEYS = ["q1", "q2", "q3", "q4"] as const;

interface AssistantPanelProps {
  role: Role;
  status: AssistantStatus;
  turns: readonly AssistantTurn[];
  /** The question box, focused when the panel opens and after each Answer. */
  inputRef: RefObject<HTMLTextAreaElement | null>;
  onAnswered: (turn: AssistantTurn) => void;
  /** Called when a source link is followed, so the sheet can close. */
  onNavigate: () => void;
}

/**
 * The Assistant panel inside the shell's sheet (ai-help-assistant 5.3):
 * the conversation, newest last (1.4); up to four example Questions for the
 * Role while it is empty (1.7); a labelled textarea with a counter that blocks
 * at the limit (1.6); a pending send with a polite announcement (1.5); Answers
 * through BidiText with their source links (7.4); today's remaining count
 * (5.3); and a plain failure message with a retry when it can help (8.1).
 */
export function AssistantPanel({
  role,
  status,
  turns,
  inputRef: input,
  onAnswered,
  onNavigate,
}: AssistantPanelProps) {
  const { t, i18n } = useTranslation();
  const ask = useAskAssistant();
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const inputId = useId();
  const newest = useRef<HTMLLIElement>(null);
  const max = status.question_max_chars;
  const tooLong = question.length > max;
  const blank = question.trim().length === 0;
  const outOfQuestions = status.remaining_today <= 0;

  useEffect(() => {
    newest.current?.scrollIntoView?.({ block: "nearest" });
  }, [turns.length]);

  const send = (text: string) => {
    setAsked(text);
    ask.mutate(
      { question: text, language: assistantLanguage(i18n.language) },
      {
        onSuccess: (answer) => {
          onAnswered({ question: text, answer });
          setQuestion("");
          ask.reset();
          // The send button disables itself while pending; bring focus back to
          // the question box instead of leaving it on the page.
          input.current?.focus();
        },
      },
    );
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (blank || tooLong || ask.isPending) return;
    send(question.trim());
  };

  const failure = ask.isError ? assistantErrorMessage(ask.error) : null;
  const failureText = failure
    ? failure.key === "assistant.errors.limitReached"
      ? failure.retryAfter
        ? t(failure.key, {
            time: formatTime(failure.retryAfter, i18n.language),
          })
        : t("assistant.errors.limitReachedTomorrow")
      : t(failure.key)
    : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-col gap-1 border-b p-4 pe-12">
        <SheetTitle className="text-lg font-semibold">
          {t("assistant.title")}
        </SheetTitle>
        <SheetDescription>{t("assistant.intro")}</SheetDescription>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {turns.length === 0 ? (
          <section
            aria-labelledby={`${inputId}-examples`}
            className="flex flex-col gap-3"
          >
            <h2
              id={`${inputId}-examples`}
              className="text-muted-foreground text-sm font-medium"
            >
              {t("assistant.examplesTitle")}
            </h2>
            <ul
              className="flex flex-col gap-2"
              data-testid="assistant-examples"
            >
              {EXAMPLE_KEYS.map((key) => (
                <li key={key}>
                  <Button
                    type="button"
                    variant="outline"
                    className="h-auto min-h-10 w-full justify-start py-2 text-start whitespace-normal"
                    onClick={() => {
                      setQuestion(t(`assistant.examples.${role}.${key}`));
                      input.current?.focus();
                    }}
                  >
                    {t(`assistant.examples.${role}.${key}`)}
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        ) : (
          <ol className="flex flex-col gap-4" data-testid="assistant-turns">
            {turns.map((turn, index) => (
              <li
                key={index}
                ref={index === turns.length - 1 ? newest : undefined}
                className="flex flex-col gap-2"
              >
                <div className="bg-muted ms-8 rounded-lg px-3 py-2">
                  <p className="text-muted-foreground text-xs font-medium">
                    {t("assistant.you")}
                  </p>
                  <BidiText block className="whitespace-pre-wrap">
                    {turn.question}
                  </BidiText>
                </div>
                <div className="bg-card me-8 flex flex-col gap-2 rounded-lg border px-3 py-2">
                  <p className="text-muted-foreground text-xs font-medium">
                    {t("assistant.answerLabel")}
                  </p>
                  <BidiText block className="whitespace-pre-wrap">
                    {turn.answer.text}
                  </BidiText>
                  {turn.answer.sources.length > 0 && (
                    <nav aria-label={t("assistant.sourcesTitle")}>
                      <ul className="flex flex-col gap-1 text-sm">
                        {turn.answer.sources.map((source) => (
                          <li key={`${source.path}-${source.label_key}`}>
                            <Link
                              to={source.path}
                              onClick={onNavigate}
                              className="text-primary focus-visible:ring-ring rounded-sm underline-offset-4 outline-none hover:underline focus-visible:ring-3"
                            >
                              {t(source.label_key, {
                                ...isolate(source.label_args),
                                interpolation: { escapeValue: false },
                              })}
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </nav>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>

      <form
        onSubmit={onSubmit}
        noValidate
        className="flex flex-col gap-3 border-t p-4"
        aria-busy={ask.isPending || undefined}
      >
        <FormField
          id={inputId}
          label={t("assistant.inputLabel")}
          helper={t("assistant.counter", {
            count: question.length,
            max,
          })}
        >
          {(control) => (
            <textarea
              {...control}
              ref={input}
              rows={3}
              maxLength={max}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                  onSubmit(event);
                }
              }}
              className={`${textareaClass} min-h-20 resize-y`}
              data-testid="assistant-input"
            />
          )}
        </FormField>
        <FormError
          testId="assistant-error"
          message={failureText}
          action={
            failure?.retry ? (
              <Button
                type="button"
                variant="outline"
                className="ms-auto"
                onClick={() => send(asked)}
              >
                {t("assistant.retry")}
              </Button>
            ) : undefined
          }
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p
            className="text-muted-foreground text-sm tabular-nums"
            data-testid="assistant-remaining"
          >
            {t("assistant.remaining", { count: status.remaining_today })}
          </p>
          <SubmitButton
            pending={ask.isPending}
            pendingLabel={t("assistant.pending")}
            disabled={blank || tooLong || outOfQuestions}
          >
            {t("assistant.send")}
          </SubmitButton>
        </div>
        <p role="status" aria-live="polite" className="sr-only">
          {ask.isPending ? t("assistant.pending") : ""}
        </p>
      </form>
    </div>
  );
}

/** Wraps each label argument (a job title, a name) in a first-strong isolate. */
function isolate(args: Record<string, string>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(args).map(([key, value]) => [key, `⁨${value}⁩`]),
  );
}

/** The renewal time in the interface language, on the platform's clock. */
function formatTime(iso: string, language: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(language, {
    timeStyle: "short",
    timeZone: "Asia/Jerusalem",
  }).format(date);
}
