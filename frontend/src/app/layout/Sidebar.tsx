import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import AssignmentOutlined from '@mui/icons-material/AssignmentOutlined';
import BugReportOutlined from '@mui/icons-material/BugReportOutlined';
import CodeOutlined from '@mui/icons-material/CodeOutlined';
import DashboardOutlined from '@mui/icons-material/DashboardOutlined';
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import RuleOutlined from '@mui/icons-material/RuleOutlined';
import SmartToyOutlined from '@mui/icons-material/SmartToyOutlined';
import Box from '@mui/material/Box';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import ListSubheader from '@mui/material/ListSubheader';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import type { ReactElement } from 'react';
import { NavLink } from 'react-router';

import { config } from '../../config/env';
import { NAVIGATION, type NavIconKey, type NavItem } from '../../shared/navigation';
import { useSession } from '../../features/session/useSession';
import { brand } from '../theme';

const ICONS: Record<NavIconKey, ReactElement> = {
  overview: <DashboardOutlined fontSize="small" />,
  projects: <FolderOutlined fontSize="small" />,
  requirements: <DescriptionOutlined fontSize="small" />,
  tasks: <AssignmentOutlined fontSize="small" />,
  templates: <RuleOutlined fontSize="small" />,
  ai: <SmartToyOutlined fontSize="small" />,
  architecture: <AccountTreeOutlined fontSize="small" />,
  development: <CodeOutlined fontSize="small" />,
  testing: <BugReportOutlined fontSize="small" />,
};

const itemSx = {
  mx: 1,
  borderRadius: 1,
  color: '#C9D3E0',
  '& .MuiListItemIcon-root': { color: 'inherit', minWidth: 36 },
  '&:hover': { backgroundColor: brand.navyLight },
  '&.active': { backgroundColor: brand.teal, color: '#FFFFFF' },
} as const;

function EnabledItem({ item }: { item: NavItem }) {
  return (
    <ListItemButton component={NavLink} to={item.path} end sx={itemSx}>
      <ListItemIcon>{ICONS[item.icon]}</ListItemIcon>
      <ListItemText primary={item.label} />
    </ListItemButton>
  );
}

function DisabledItem({ item }: { item: NavItem }) {
  const hint = `${item.label} — available in ${item.deliveredIn ?? 'a later phase'}`;
  return (
    <Tooltip title={hint} placement="right">
      {/* span wrapper: tooltips need an element that receives pointer events */}
      <span>
        <ListItemButton disabled aria-label={hint} sx={{ ...itemSx, '&.Mui-disabled': { opacity: 0.55 } }}>
          <ListItemIcon>{ICONS[item.icon]}</ListItemIcon>
          <ListItemText primary={item.label} />
          <LockOutlined sx={{ fontSize: 14 }} />
        </ListItemButton>
      </span>
    </Tooltip>
  );
}

export function Sidebar() {
  const { me } = useSession();
  const allowed = (item: NavItem) => !item.permission || (me?.permissions.includes(item.permission) ?? false);
  return (
    <Box
      component="nav"
      aria-label="Main navigation"
      sx={{ height: '100%', backgroundColor: brand.navy, color: '#FFFFFF', overflowY: 'auto' }}
    >
      <Box sx={{ px: 2.5, py: 2.5 }}>
        <Typography variant="h3" component="p" sx={{ color: '#FFFFFF' }}>
          {config.appName}
        </Typography>
        <Typography variant="caption" sx={{ color: brand.textMuted }}>
          Requirement Phase
        </Typography>
      </Box>

      {NAVIGATION.map((section) => (
        <List
          key={section.id}
          dense
          subheader={
            section.title ? (
              <ListSubheader
                disableSticky
                sx={{
                  backgroundColor: 'transparent',
                  color: brand.textMuted,
                  fontSize: 11,
                  letterSpacing: 1,
                  textTransform: 'uppercase',
                  lineHeight: '32px',
                }}
              >
                {section.title}
              </ListSubheader>
            ) : undefined
          }
        >
          {section.items.filter(allowed).map((item) =>
            item.enabled ? (
              <EnabledItem key={item.id} item={item} />
            ) : (
              <DisabledItem key={item.id} item={item} />
            ),
          )}
        </List>
      ))}
    </Box>
  );
}
