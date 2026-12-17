/**
 * Public runtime configuration for the frontend.
 *
 * Only VITE_* variables reach the browser, and they are PUBLIC. Secrets must never be
 * configured here (see docs/architecture/configuration.md).
 */

export interface AppConfig {
  /** Display name shown in the sidebar and browser tab. */
  readonly appName: string;
  /** Base URL of the backend API, without a trailing slash. Used from Phase 1.5. */
  readonly apiBaseUrl: string;
}

export class ConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ConfigError';
  }
}

const DEFAULTS: AppConfig = {
  appName: 'AI SDLC',
  apiBaseUrl: 'http://localhost:8000/api/v1',
};

type RawEnv = Partial<Record<'VITE_APP_NAME' | 'VITE_API_BASE_URL', string | undefined>>;

function parseApiBaseUrl(value: string): string {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new ConfigError(`VITE_API_BASE_URL is not a valid URL: "${value}"`);
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new ConfigError('VITE_API_BASE_URL must use http or https');
  }
  if (url.username || url.password) {
    throw new ConfigError('VITE_API_BASE_URL must not contain credentials');
  }
  return value.replace(/\/+$/, '');
}

/** Validates raw environment values and returns typed configuration. Throws ConfigError. */
export function loadConfig(raw: RawEnv): AppConfig {
  const appName = raw.VITE_APP_NAME?.trim() || DEFAULTS.appName;
  if (appName.length > 60) {
    throw new ConfigError('VITE_APP_NAME must be 60 characters or fewer');
  }

  const apiBaseUrlRaw = raw.VITE_API_BASE_URL?.trim() || DEFAULTS.apiBaseUrl;

  return Object.freeze({
    appName,
    apiBaseUrl: parseApiBaseUrl(apiBaseUrlRaw),
  });
}

/** Configuration for the running application, validated once at startup. */
export const config: AppConfig = loadConfig(import.meta.env);
