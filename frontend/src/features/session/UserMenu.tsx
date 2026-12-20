import PersonOutlined from '@mui/icons-material/PersonOutlined';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Switch from '@mui/material/Switch';
import FormControlLabel from '@mui/material/FormControlLabel';
import Box from '@mui/material/Box';
import { useState } from 'react';

import { useSession } from './useSession';

/** Local-development user switcher (synthetic demo users only). */
export function UserMenu() {
  const { config, me, devUser, mfa, switchUser, setMfa } = useSession();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (config?.mode !== 'local') return null;
  const label = me?.user.display_name ?? (devUser ? devUser : 'Choose a demo user');
  return (
    <>
      <Chip size="small" color="warning" variant="outlined" label="Local dev sign-in" sx={{ mr: 1, display: { xs: 'none', sm: 'inline-flex' } }} />
      <Button variant="outlined" size="small" onClick={(e) => setAnchor(e.currentTarget)} aria-haspopup="menu" aria-label={label}
        sx={{ minWidth: 40, whiteSpace: 'nowrap' }}>
        <PersonOutlined fontSize="small" sx={{ display: { sm: 'none' } }} />
        <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>{label}</Box>
      </Button>
      <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
        <Box sx={{ px: 2, py: 0.5 }}>
          <FormControlLabel
            control={<Switch size="small" checked={mfa} onChange={(e) => setMfa(e.target.checked)} />}
            label="Simulate MFA verified"
          />
        </Box>
        <Divider />
        {config.dev_users.map((u) => (
          <MenuItem
            key={u.email}
            selected={u.email === devUser}
            onClick={() => {
              switchUser(u.email);
              setAnchor(null);
            }}
          >
            <ListItemText primary={u.display_name} secondary={u.job_title ?? u.email} />
          </MenuItem>
        ))}
        {devUser && (
          <MenuItem
            onClick={() => {
              switchUser(null);
              setAnchor(null);
            }}
          >
            Sign out
          </MenuItem>
        )}
      </Menu>
    </>
  );
}
