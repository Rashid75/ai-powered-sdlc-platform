import { api } from './client';

export interface ReadyStatus {
  status: 'ok' | 'degraded';
  checks: Record<string, 'ok' | 'failed'>;
}

export interface ServiceMeta {
  service: string;
  version: string;
  environment: 'local' | 'test' | 'staging' | 'production';
  api_version: 'v1';
}

export async function getReady(): Promise<ReadyStatus> {
  // 503 still carries a body describing which check failed.
  const response = await api.get<ReadyStatus>('/health/ready', {
    validateStatus: (s) => s === 200 || s === 503,
  });
  return response.data;
}

export async function getMeta(): Promise<ServiceMeta> {
  return (await api.get<ServiceMeta>('/meta')).data;
}
