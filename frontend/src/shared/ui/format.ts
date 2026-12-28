import type { Task } from '../api/types';

/** "ai_suggestion" -> "Ai suggestion"; codes are shown readably without a lookup table. */
/** Words that read as acronyms ("qa_engineer" is "QA engineer", not "Qa engineer"). */
const ACRONYMS: Record<string, string> = { qa: 'QA', ux: 'UX', ai: 'AI', api: 'API', nfr: 'NFR' };

/** Codes whose plain reading would mislead or is too long. */
const LABELS: Record<string, string> = { stakeholder_confirmed: 'Confirmed' };

export function humanize(value: string): string {
  if (LABELS[value]) return LABELS[value];
  const text = value.replace(/[_.]/g, ' ').split(' ').map((w) => ACRONYMS[w] ?? w).join(' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The requirement has its own line, so "REQ-003: 4 items…" reads "4 items…". */
export function taskTitle(task: Task): string {
  const prefix = `${task.requirement_key}: `;
  if (!task.title.startsWith(prefix)) return task.title;
  const rest = task.title.slice(prefix.length);
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}
