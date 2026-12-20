/** Secondary text. MUI 9 ignores `color="text.secondary"` on Typography, so it goes through `sx`. */
export const muted = { color: 'text.secondary' } as const;

/** Lines a table's first and last column up with its card's title bar. */
export const edge = {
  '& th:first-of-type, & td:first-of-type': { pl: 2.5 },
  '& th:last-of-type, & td:last-of-type': { pr: 2.5 },
} as const;
