import type { Task } from '../api/types';

/** "ai_suggestion" -> "Ai suggestion"; codes are shown readably without a lookup table. */
export function humanize(value: string): string {
  const text = value.replace(/[_.]/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The requirement has its own line, so "REQ-003: 4 items…" reads "4 items…". */
export function taskTitle(task: Task): string {
  const prefix = `${task.requirement_key}: `;
  if (!task.title.startsWith(prefix)) return task.title;
  const rest = task.title.slice(prefix.length);
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}
