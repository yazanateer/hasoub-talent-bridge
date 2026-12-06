interface ImportMetaEnv {
  /** The single public API origin, e.g. "/api" in dev or "https://api.example.org". */
  readonly VITE_API_ORIGIN?: string;
  /** Thread Poll_Interval in whole seconds, 5 to 300; anything else means 15. */
  readonly VITE_THREAD_POLL_INTERVAL_SECONDS?: string;
  /** IANA zone the admin dashboard formats in; unset means "Asia/Jerusalem". */
  readonly VITE_BUSINESS_DAY_TIMEZONE?: string;
  /** "false" disables the public "request a referral" entry; anything else enables it. */
  readonly VITE_REFERRAL_REQUESTS_ENABLED?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
