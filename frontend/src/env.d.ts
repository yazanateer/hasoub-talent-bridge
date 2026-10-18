interface ImportMetaEnv {
  /** The single public API origin, e.g. "/api" in dev or "https://api.example.org". */
  readonly VITE_API_ORIGIN?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
