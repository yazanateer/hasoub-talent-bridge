import { AxiosError, AxiosHeaders } from "axios";

/** An axios error carrying the backend error envelope. */
export function apiError(
  status: number,
  code: string,
  field: string | null = null,
): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError("failed", String(status), config, null, {
    status,
    statusText: "",
    headers: {},
    config,
    data: { error: { code, message: "", field } },
  });
}

/** An axios error with no response (network failure or timeout). */
export function networkError(): AxiosError {
  return new AxiosError("Network Error", "ERR_NETWORK", {
    headers: new AxiosHeaders(),
  });
}
