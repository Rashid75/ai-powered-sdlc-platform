import Button from '@mui/material/Button';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { Link } from 'react-router';

export function NotFoundPage() {
  return (
    <Stack spacing={2} sx={{ alignItems: 'flex-start', maxWidth: 560 }}>
      <Typography variant="h1">Page not found</Typography>
      <Typography color="text.secondary">
        The page you asked for does not exist, or is not available yet.
      </Typography>
      <Button variant="contained" component={Link} to="/">
        Back to overview
      </Button>
    </Stack>
  );
}
