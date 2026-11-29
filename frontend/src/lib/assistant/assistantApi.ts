import { SUPPORTED_LANGUAGES, type SupportedLanguage } from "@/i18n";
import { api } from "@/lib/api";

const AI = "/ai";

/** GET /assistant/status: what the Frontend needs before showing the Assistant (5.5). */
export interface AssistantStatus {
  enabled: boolean;
  daily_limit: number;
  question_max_chars: number;
  remaining_today: number;
}

/** A link under an Answer; the label is translated with its arguments. */
export interface AssistantSource {
  label_key: string;
  label_args: Record<string, string>;
  path: string;
}

/** POST /assistant/questions: an Answer and today's remaining Questions. */
export interface AssistantAnswer {
  text: string;
  sources: AssistantSource[];
  /** False for the "don't know" and refusal texts. */
  grounded: boolean;
  remaining_today: number;
}

export interface AssistantQuestion {
  question: string;
  language: SupportedLanguage;
}

/** The interface language as the Assistant takes it; anything else asks in English. */
export function assistantLanguage(
  language: string | undefined,
): SupportedLanguage {
  const base = (language ?? "").split("-")[0];
  return (SUPPORTED_LANGUAGES as readonly string[]).includes(base ?? "")
    ? (base as SupportedLanguage)
    : "en";
}

export async function fetchAssistantStatus(): Promise<AssistantStatus> {
  const { data } = await api.get<AssistantStatus>(`${AI}/assistant/status`);
  return data;
}

/** Sends one Question. Its text goes only in the body, never in the address. */
export async function askAssistant(
  body: AssistantQuestion,
): Promise<AssistantAnswer> {
  const { data } = await api.post<AssistantAnswer>(
    `${AI}/assistant/questions`,
    body,
  );
  return data;
}
