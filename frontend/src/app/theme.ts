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
} as const;

export const SIDEBAR_WIDTH = 248;

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: brand.teal, dark: brand.tealDark, contrastText: '#FFFFFF' },
    secondary: { main: brand.amber, contrastText: brand.navy },
    background: { default: brand.background, paper: '#FFFFFF' },
    text: { primary: brand.navy },
  },
  typography: {
    fontFamily: '"Inter Variable", "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
    h1: { fontSize: '1.75rem', fontWeight: 700 },
    h2: { fontSize: '1.25rem', fontWeight: 600 },
    h3: { fontSize: '1rem', fontWeight: 600 },
    button: { textTransform: 'none', fontWeight: 600 },
  },
  shape: { borderRadius: 8 },
  components: {
    MuiCard: {
      defaultProps: { variant: 'outlined' },
    },
  },
});
