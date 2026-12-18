import Box from '@mui/material/Box';
import Drawer from '@mui/material/Drawer';
import { useState } from 'react';
import { Outlet } from 'react-router';

import { SIDEBAR_WIDTH } from '../theme';
import { type Crumb, CrumbsContext } from './crumbs';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

/** Application shell: permanent sidebar on desktop, temporary drawer on small screens. */
export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [crumbs, setCrumbs] = useState<Crumb[] | null>(null);

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <Box component="aside" sx={{ width: { md: SIDEBAR_WIDTH }, flexShrink: { md: 0 } }}>
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          onClick={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: 'block', md: 'none' },
            '& .MuiDrawer-paper': { width: SIDEBAR_WIDTH, border: 0 },
          }}
        >
          <Sidebar />
        </Drawer>
        <Drawer
          variant="permanent"
          open
          sx={{
            display: { xs: 'none', md: 'block' },
            '& .MuiDrawer-paper': { width: SIDEBAR_WIDTH, border: 0 },
          }}
        >
          <Sidebar />
        </Drawer>
      </Box>

      <Box sx={{ flexGrow: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <TopBar onMenuClick={() => setMobileOpen(true)} crumbs={crumbs} />
        <Box component="main" sx={{ flexGrow: 1, p: { xs: 2, md: 4 } }}>
          <CrumbsContext.Provider value={setCrumbs}>
            <Outlet />
          </CrumbsContext.Provider>
        </Box>
      </Box>
    </Box>
  );
}
