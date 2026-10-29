import { isAxiosError } from "axios";

import { API_ORIGIN, api } from "@/lib/api";

/** candidate-service behind the single public API origin. */
const CANDIDATES = "/candidates";
const OWN_CV = `${CANDIDATES}/candidates/me/cv`;

export const PARSE_STATUSES = [
  "Uploaded",
  "Parsing",
  "Parsed",
  "Confirmed",
  "Failed",
] as const;
export type ParseStatus = (typeof PARSE_STATUSES)[number];

/** CvVersionSelf. */
export interface CvVersion {
  id: string;
  parse_status: ParseStatus;
  original_file_name: string;
  detected_file_type: string;
  file_size_bytes: number;
  uploaded_at: string;
  is_current: boolean;
  corrections: Record<string, string> | null;
  confirmed_facts: Record<string, string> | null;
  confirmed_at: string | null;
}

/** CvDocumentSelf. */
export interface CvDocument {
  id: string;
  current_version_id: string | null;
  current_facts: Record<string, string> | null;
  versions: CvVersion[];
}

export interface ExtractedField {
  name: string;
  value: string;
  confidence: number;
  provenance: { start: number; end: number; text: string };
  corrected_value: string | null;
}

/** StructuredExtractionSelf. */
export interface StructuredExtraction {
  version_id: string;
  fields: ExtractedField[];
}

export interface FileAccess {
  url: string;
  expires_in_seconds: number;
}

/** The caller's CV document, or null before the first upload. */
export async function fetchOwnCv(): Promise<CvDocument | null> {
  try {
    const { data } = await api.get<CvDocument>(OWN_CV);
    return data;
  } catch (error) {
    // 404: registered but no CV uploaded yet.
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function uploadCv(file: File): Promise<CvVersion> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<CvVersion>(OWN_CV, form, {
    // Uploads can exceed the default timeout on slow links.
    timeout: 60_000,
  });
  return data;
}

export async function fetchExtraction(
  versionId: string,
): Promise<StructuredExtraction> {
  const { data } = await api.get<StructuredExtraction>(
    `${OWN_CV}/versions/${versionId}/extraction`,
  );
  return data;
}

export async function submitCorrections(
  versionId: string,
  corrections: Record<string, string>,
): Promise<CvVersion> {
  const { data } = await api.put<CvVersion>(
    `${OWN_CV}/versions/${versionId}/corrections`,
    { corrections },
  );
  return data;
}

export async function confirmCv(
  versionId: string,
  corrections: Record<string, string>,
): Promise<CvVersion> {
  const { data } = await api.post<CvVersion>(
    `${OWN_CV}/versions/${versionId}/confirm`,
    { corrections },
  );
  return data;
}

export async function retryCvParse(versionId: string): Promise<CvVersion> {
  const { data } = await api.post<CvVersion>(
    `${OWN_CV}/versions/${versionId}/retry`,
  );
  return data;
}

/**
 * A time-limited link to the original file. Relative links point at
 * candidate-service and are resolved against the single public API origin.
 */
export async function fetchCvFileAccess(
  versionId: string,
): Promise<FileAccess> {
  const { data } = await api.get<FileAccess>(
    `${OWN_CV}/versions/${versionId}/file`,
  );
  const url = /^https?:\/\//.test(data.url)
    ? data.url
    : `${API_ORIGIN}${CANDIDATES}${data.url}`;
  return { ...data, url };
}

interface CvErrorEnvelope {
  error?: {
    code?: string;
    max_file_size_bytes?: number;
    parse_status?: ParseStatus;
  };
}

/** The CV-related fields of the backend error envelope, if any. */
export function cvErrorOf(error: unknown): CvErrorEnvelope["error"] {
  if (!isAxiosError(error)) return undefined;
  const body = error.response?.data as CvErrorEnvelope | undefined;
  return typeof body === "object" && body !== null ? body.error : undefined;
}

const MESSAGE_BY_CODE: Record<string, string> = {
  cv_file_type_not_accepted: "cv.errors.fileType",
  cv_file_too_large: "cv.errors.fileTooLarge",
  cv_file_empty: "cv.errors.fileEmpty",
  cv_status_conflict: "cv.errors.conflict",
  dependency_unavailable: "cv.errors.unavailable",
};

/** The i18n key and interpolation values describing a failed CV request. */
export function cvErrorMessage(error: unknown): {
  key: string;
  values?: Record<string, string | number>;
} {
  const body = cvErrorOf(error);
  const key = (body?.code && MESSAGE_BY_CODE[body.code]) || "cv.errors.generic";
  if (body?.code === "cv_file_too_large" && body.max_file_size_bytes) {
    const maxMb =
      Math.round((body.max_file_size_bytes / (1024 * 1024)) * 10) / 10;
    return { key, values: { maxMb } };
  }
  return { key };
}
