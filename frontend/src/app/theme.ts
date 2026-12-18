import { createTheme } from '@mui/material/styles';

/** Colour tokens taken from the Requirement Phase mock screens. */
export const brand = {
  navy: '#0F1B2D',
  navyLight: '#1A2A42',
  teal: '#0F9D8A',
  tealDark: '#0B7A6B',
  amber: '#F2A93B',
  background: '#F5F7FA',
  textMuted: '#8A97A8',
  /** Workspace accent from the 2026-12 redesign; the sidebar keeps teal. */
  indigo: '#5B5BD6',
  indigoDark: '#4646B8',
  indigoSoft: '#EEF0FF',
} as const;

export const SIDEBAR_WIDTH = 248;

/** Neutral tones shared by cards, tables and panels. */
export const surface = {
  border: '#E3E8EF',
  subtle: '#F8FAFC',
  muted: '#64748B',
  shadow: '0 1px 2px rgba(16, 24, 40, 0.04), 0 1px 3px rgba(16, 24, 40, 0.06)',
} as const;

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: brand.indigo, dark: brand.indigoDark, light: brand.indigoSoft, contrastText: '#FFFFFF' },
    secondary: { main: brand.amber, contrastText: brand.navy },
    background: { default: '#F8F9FC', paper: '#FFFFFF' },
    text: { primary: brand.navy, secondary: surface.muted },
    divider: surface.border,
  },
  typography: {
    fontFamily: '"Inter Variable", "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
    h1: { fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.01em' },
    h2: { fontSize: '1.25rem', fontWeight: 600, letterSpacing: '-0.005em' },
    h3: { fontSize: '1rem', fontWeight: 600 },
    body2: { lineHeight: 1.55 },
    overline: { fontSize: '0.6875rem', fontWeight: 600, letterSpacing: '0.08em', lineHeight: 1.6 },
    button: { textTransform: 'none', fontWeight: 600 },
  },
  shape: { borderRadius: 8 },
  components: {
    // Plain router links inside screens: brand colour, underline only on hover.
    MuiCssBaseline: {
      styleOverrides: {
        'main a:not(.MuiButtonBase-root):not(.MuiLink-root)': { color: brand.indigoDark, textDecoration: 'none', fontWeight: 500 },
        'main a:not(.MuiButtonBase-root):not(.MuiLink-root):hover': { textDecoration: 'underline' },
      },
    },
    MuiCard: {
      defaultProps: { variant: 'outlined' },
      styleOverrides: {
        root: { borderRadius: 12, borderColor: surface.border, boxShadow: surface.shadow },
      },
    },
    MuiCardContent: {
      styleOverrides: { root: { padding: 20, '&:last-child': { paddingBottom: 20 } } },
    },
    MuiPaper: {
      styleOverrides: { outlined: { borderColor: surface.border } },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: { root: { borderRadius: 8 }, sizeSmall: { padding: '4px 10px' } },
    },
    MuiChip: {
      styleOverrides: {
        root: { borderRadius: 6, fontWeight: 500 },
        sizeSmall: { height: 22, fontSize: '0.75rem' },
        outlined: { backgroundColor: '#FFFFFF' },
      },
    },
    MuiAlert: {
      styleOverrides: {
        root: {
          borderRadius: 10,
          alignItems: 'center',
          variants: [
            { props: { variant: 'standard', severity: 'info' }, style: { border: '1px solid #CFE3F7' } },
            { props: { variant: 'standard', severity: 'warning' }, style: { border: '1px solid #F7DFB5' } },
            { props: { variant: 'standard', severity: 'error' }, style: { border: '1px solid #F5C9C9' } },
            { props: { variant: 'standard', severity: 'success' }, style: { border: '1px solid #C8E6D3' } },
          ],
        },
      },
    },
    MuiTableCell: {
      styleOverrides: {
        root: { borderColor: surface.border, paddingTop: 10, paddingBottom: 10 },
        head: {
          backgroundColor: surface.subtle, color: surface.muted, fontSize: '0.75rem', fontWeight: 600,
          textTransform: 'uppercase', letterSpacing: '0.04em', whiteSpace: 'nowrap',
        },
      },
    },
    MuiTableRow: {
      styleOverrides: {
        root: {
          '&:last-child td': { borderBottom: 0 },
          'tbody &:hover': { backgroundColor: surface.subtle },
        },
      },
    },
    MuiTab: {
      styleOverrides: { root: { textTransform: 'none', fontWeight: 600, minHeight: 44 } },
    },
    MuiTabs: {
      styleOverrides: { root: { minHeight: 44 }, indicator: { height: 3, borderRadius: 3 } },
    },
    MuiOutlinedInput: {
      styleOverrides: { notchedOutline: { borderColor: '#D5DCE5' } },
    },
    MuiLinearProgress: {
      styleOverrides: { root: { borderRadius: 4 } },
    },
  },
});
