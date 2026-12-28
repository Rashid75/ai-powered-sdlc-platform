import InfoOutlined from '@mui/icons-material/InfoOutlined';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

/** What the server really does: keep in step with the storage policy in
 * docs/implementation/code-sources.md and with filters.py and redact.py. */
const PARTS: { title: string; intro?: string; points: string[] }[] = [
  {
    title: 'How the code is read',
    points: [
      'The platform has read-only access and cannot change anything on GitHub.',
      'The code is downloaded temporarily for one analysis, then deleted, even if the analysis fails.',
    ],
  },
  {
    title: 'What is never opened',
    intro: 'These files are skipped, even when they are in the repository:',
    points: [
      '.env files, private keys, certificates and credential files',
      'Images, videos, archives and other files that are not source code or text',
      'Dependency and build folders such as node_modules and dist, and lock files',
      'Files larger than 1 MB',
    ],
  },
  {
    title: 'Secrets inside code files',
    points: [
      'Passwords, API keys, tokens, IBANs and card numbers that the platform recognises are removed before the file is analysed.',
      'This works by pattern, so it can miss an unusual one. Do not keep secrets in code.',
    ],
  },
  {
    title: 'What is saved',
    points: [
      'File paths, languages, sizes and commit references',
      'Names of routes, database entities, classes and functions, with their file and line',
      'Simple rule values, such as MAX_DAYS = 30',
      'Names and versions of the packages the code uses',
    ],
  },
  {
    title: 'What the AI receives',
    points: ['Only the saved names, simple values and file locations that match a requirement. Never the code itself.'],
  },
];

/** The info icon beside "Source code": how the code is read, what is skipped and what is kept. */
export function CodeHandlingInfo() {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <Tooltip title="How your code is handled">
        <IconButton size="small" aria-label="How your code is handled" aria-haspopup="dialog" onClick={() => setOpen(true)}>
          <InfoOutlined fontSize="small" />
        </IconButton>
      </Tooltip>
      <Dialog open={open} onClose={close} aria-labelledby="code-handling-title" maxWidth="sm" fullWidth>
        <DialogTitle id="code-handling-title">Your source code is not saved</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2}>
            {PARTS.map((p) => (
              <div key={p.title}>
                <Typography variant="h3" component="h3" sx={{ fontSize: 15 }}>{p.title}</Typography>
                {p.intro && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{p.intro}</Typography>}
                <Typography variant="body2" component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5, '& li': { mb: 0.25 } }}>
                  {p.points.map((x) => <li key={x}>{x}</li>)}
                </Typography>
              </div>
            ))}
          </Stack>
        </DialogContent>
        <DialogActions><Button onClick={close}>Close</Button></DialogActions>
      </Dialog>
    </>
  );
}
