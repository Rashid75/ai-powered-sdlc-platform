const DAY = 86_400_000;

/** Whole days from today to a date-only value ("2026-12-24"), in the reader's time zone. */
export function daysUntil(date: string, now = new Date()): number {
  const [y = 0, m = 1, d = 1] = date.split('-').map(Number);
  // UTC on both sides, so a daylight-saving change never shifts the count.
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / DAY);
}

export function dueLabel(date: string, now = new Date()): string {
  const days = daysUntil(date, now);
  if (days < 0) return `Overdue by ${-days} ${days === -1 ? 'day' : 'days'}`;
  if (days === 0) return 'Due today';
  if (days === 1) return 'Due tomorrow';
  return `Due ${new Date(`${date}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}`;
}

/** "5 min ago", "3 h ago", "Yesterday", then the date. */
export function timeAgo(value: string, now = new Date()): string {
  const then = new Date(value);
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000);
  if (minutes < 1) return 'Just now';
  if (minutes < 60) return `${minutes} min ago`;
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(then).setHours(0, 0, 0, 0)) / DAY);
  if (days === 0) return `${Math.floor(minutes / 60)} h ago`;
  if (days === 1) return 'Yesterday';
  if (days < 7) return `${days} days ago`;
  return then.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}
