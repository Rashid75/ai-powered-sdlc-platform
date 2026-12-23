/** Plain-language labels for what the server reports about an analysis. */

export const SKIP_REASONS: Record<string, string> = {
  excluded_folder: 'Dependency, build and tool folders',
  secret_file: 'Secret files (never read)',
  generated: 'Lock files and generated files',
  unsupported_type: 'Not source code (images, binaries, archives)',
  too_large: 'Files larger than 1 MB',
  binary: 'Binary content',
  unsafe_path: 'Unsafe file paths',
  duplicate: 'Duplicates',
  over_limit: 'Over the size or file limit',
  index_limit: 'Files beyond the code index limit',
};

export const REDACTION_KINDS: Record<string, string> = {
  private_key: 'private keys',
  aws_access_key: 'AWS keys',
  github_token: 'GitHub tokens',
  slack_token: 'Slack tokens',
  google_api_key: 'Google API keys',
  anthropic_key: 'Anthropic keys',
  openai_key: 'OpenAI keys',
  stripe_key: 'Stripe keys',
  azure_storage_key: 'Azure storage keys',
  jwt: 'JWTs',
  url_password: 'passwords in URLs',
  assigned_secret: 'passwords and secrets in code',
  iban: 'IBANs',
  national_id: 'national ID numbers',
  card_number: 'card numbers',
  in_unchanged_files: 'in files unchanged since the previous analysis',
};

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function summarise(counts: Record<string, number>, top = 4): string {
  return Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, top).map(([k, n]) => `${k} ${n}`).join(' · ');
}

export function total(counts: Record<string, number>): number {
  return Object.values(counts).reduce((a, b) => a + b, 0);
}

export const shortSha = (sha: string | null | undefined) => (sha ? sha.slice(0, 7) : '—');

/** The code index, in the order people look for things. */
export const INDEX_KINDS: { key: string; label: string; one: string }[] = [
  { key: 'route', label: 'API routes', one: 'route' },
  { key: 'entity', label: 'Data entities', one: 'entity' },
  { key: 'rule', label: 'Business rules', one: 'rule' },
  { key: 'class', label: 'Classes', one: 'class' },
  { key: 'function', label: 'Functions', one: 'function' },
  { key: 'dependency', label: 'Dependencies', one: 'dependency' },
];

export function indexSummary(stats: Record<string, number>): string {
  return INDEX_KINDS.slice(0, 3)
    .filter((k) => stats[k.key])
    .map((k) => `${stats[k.key]} ${k.label.toLowerCase()}`)
    .join(' · ');
}
