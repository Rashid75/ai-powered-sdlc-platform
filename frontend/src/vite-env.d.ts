/// <reference types="vite/client" />

// Public build-time configuration. Everything here is bundled into the browser:
// never add secrets, tokens or keys.
interface ImportMetaEnv {
  readonly VITE_APP_NAME?: string;
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
