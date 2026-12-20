import FolderOutlined from '@mui/icons-material/FolderOutlined';
import MenuIcon from '@mui/icons-material/Menu';
import NavigateNext from '@mui/icons-material/NavigateNext';
import AppBar from '@mui/material/AppBar';
import Breadcrumbs from '@mui/material/Breadcrumbs';
import IconButton from '@mui/material/IconButton';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Toolbar from '@mui/material/Toolbar';
import Typography from '@mui/material/Typography';
import { Link as RouterLink, useLocation } from 'react-router';

import { UserMenu } from '../../features/session/UserMenu';
import { findNavLabel } from '../../shared/navigation';
import type { Crumb } from './crumbs';
import { NotificationsButton, SearchButton } from './TopBarTools';

interface TopBarProps {
  onMenuClick: () => void;
  /** The page's own trail (e.g. REQ-012 › Intake); otherwise the section name. */
  crumbs?: Crumb[] | null;
}

export function TopBar({ onMenuClick, crumbs }: TopBarProps) {
  const { pathname } = useLocation();
  const trail: Crumb[] = crumbs ?? [{ label: findNavLabel(pathname) ?? 'Page not found' }];

  return (
    <AppBar position="sticky" elevation={0} color="inherit" sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
      <Toolbar sx={{ minHeight: { md: 72 }, gap: { xs: 1, sm: 1.5 } }}>
        <IconButton edge="start" aria-label="Open navigation" onClick={onMenuClick} sx={{ display: { md: 'none' } }}>
          <MenuIcon />
        </IconButton>
        <Breadcrumbs aria-label="Breadcrumb" separator={<NavigateNext fontSize="small" sx={{ color: 'text.disabled' }} />}
          sx={{
            flexGrow: 1, minWidth: 0, '& ol': { flexWrap: 'nowrap' }, '& li:last-of-type': { minWidth: 0 },
            // On a phone the projects icon and its separator give way to the page name; the menu has the same link.
            '& li:nth-of-type(-n+2)': { display: { xs: 'none', sm: 'flex' } },
          }}>
          <Link component={RouterLink} to="/projects" aria-label="Projects" color="text.secondary" sx={{ display: 'flex' }}>
            <FolderOutlined fontSize="small" />
          </Link>
          {trail.map((c, i) => (i < trail.length - 1 && c.to ? (
            <Link key={c.label} component={RouterLink} to={c.to} underline="hover" color="text.secondary" sx={{ fontWeight: 500, fontSize: 15, whiteSpace: 'nowrap' }}>
              {c.label}
            </Link>
          ) : (
            <Typography key={c.label} noWrap color="text.primary" aria-current={i === trail.length - 1 ? 'page' : undefined}
              sx={{ fontWeight: 600, fontSize: 15 }}>
              {c.label}
            </Typography>
          )))}
        </Breadcrumbs>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexShrink: 0 }}>
          <SearchButton />
          <NotificationsButton />
          {/* The signed-in user and the dev user switcher stay as they were, on the far right. */}
          <UserMenu />
        </Stack>
      </Toolbar>
    </AppBar>
  );
}
