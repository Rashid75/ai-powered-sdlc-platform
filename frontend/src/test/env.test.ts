import { describe, expect, it } from 'vitest';

import { ConfigError, loadConfig } from '../config/env';

describe('loadConfig', () => {
  it('uses safe defaults when nothing is set', () => {
    expect(loadConfig({})).toEqual({
      appName: 'AI SDLC',
      apiBaseUrl: 'http://localhost:8000/api/v1',
    });
  });

  it('reads and trims provided values', () => {
    const cfg = loadConfig({
      VITE_APP_NAME: '  Demo  ',
      VITE_API_BASE_URL: 'https://api.example.test/api/v1/',
    });
    expect(cfg.appName).toBe('Demo');
    expect(cfg.apiBaseUrl).toBe('https://api.example.test/api/v1');
  });

  it('returns a frozen object', () => {
    expect(Object.isFrozen(loadConfig({}))).toBe(true);
  });

  it('rejects an invalid API URL', () => {
    expect(() => loadConfig({ VITE_API_BASE_URL: 'not a url' })).toThrow(ConfigError);
  });

  it('rejects non-http protocols', () => {
    expect(() => loadConfig({ VITE_API_BASE_URL: 'ftp://example.test' })).toThrow(/http or https/);
  });

  it('rejects credentials embedded in the API URL', () => {
    expect(() => loadConfig({ VITE_API_BASE_URL: 'https://user:pass@example.test' })).toThrow(
      /must not contain credentials/,
    );
  });

  it('rejects an overly long app name', () => {
    expect(() => loadConfig({ VITE_APP_NAME: 'x'.repeat(61) })).toThrow(ConfigError);
  });
});
