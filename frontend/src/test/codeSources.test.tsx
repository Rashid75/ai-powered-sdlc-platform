import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import { ApiError } from '../shared/api/errors';
import type { CodeRepository, CodeSnapshot, GitHubInstallation, GitHubStatus, Project } from '../shared/api/types';
import { renderApp } from './renderApp';

const PROJECT: Project = {
  id: 'p1', key: 'CBP', name: 'Corporate portal', description: 'Demo project', status: 'active',
  data_classification: 'internal', owner_name: 'Omar Owner', my_roles: ['project_manager'], updated_at: '2026-12-01T10:00:00Z',
};
const SHA1 = '1111111111111111111111111111111111111111';
const SHA2 = '2222222222222222222222222222222222222222';

const snapshot = (extra: Partial<CodeSnapshot> = {}): CodeSnapshot => ({
  id: 's1', repository_id: 'r1', commit_sha: SHA1, commit_date: null, ref: 'main', mode: 'full', status: 'completed',
  file_count: 120, total_bytes: 512000, skipped: { excluded_folder: 40 }, redactions: { assigned_secret: 2 },
  languages: { Python: 100, YAML: 20 }, error: null, started_at: '2026-12-20T10:00:00Z', finished_at: '2026-12-20T10:01:00Z',
  superseded_at: null, base_snapshot_id: null, changed_files: 120, reused_files: 0, deleted_files: 0,
  index_stats: { route: 12, entity: 4, rule: 3, class: 20, function: 80, dependency: 9 }, details_purged_at: null,
  created_at: '2026-12-20T10:00:00Z', created_by: 'u1', created_by_name: 'Priya Manager', ...extra,
});
const status = (extra: Partial<GitHubStatus> = {}): GitHubStatus => ({
  api_host: 'api.github.com', web_host: 'github.com', app_configured: true, ...extra,
});
const INSTALLATION: GitHubInstallation = {
  id: 'l1', installation_id: 7, account_login: 'acme', account_type: 'Organization', repository_selection: 'selected',
  status: 'active', created_at: '2026-12-22T10:00:00Z',
};
const repository = (extra: Partial<CodeRepository> = {}): CodeRepository => ({
  id: 'r1', project_id: 'p1', provider: 'github', github_id: 42, owner: 'acme', name: 'payments', full_name: 'acme/payments',
  visibility: 'private', auth_method: 'app', installation_id: 7, default_branch: 'main', tracked_branch: 'main', status: 'connected', latest_commit_sha: SHA2,
  last_checked_at: '2026-12-21T10:00:00Z', disconnected_at: null, created_at: '2026-12-20T10:00:00Z', created_by: 'u1',
  created_by_name: 'Priya Manager', current_snapshot: snapshot(), latest_snapshot: snapshot(), stale: false, ...extra,
});

describe('Source code section (GitHub only)', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'pm@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u1', email: 'pm@example.test', display_name: 'Priya Manager', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['project.view', 'project.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'project').mockResolvedValue(PROJECT);
    vi.spyOn(endpoints, 'members').mockResolvedValue([]);
    vi.spyOn(endpoints, 'requirements').mockResolvedValue({ items: [], total: 0, limit: 10, offset: 0, status_counts: {} });
    vi.mocked(endpoints.repositories).mockResolvedValue([]);
  });

  it('offers only GitHub: no local folder upload', async () => {
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    expect(await within(section).findByRole('button', { name: 'Connect GitHub repository' })).toBeInTheDocument();
    expect(within(section).queryByRole('button', { name: /local folder/i })).not.toBeInTheDocument();
    expect(within(section).getByText('No repository connected yet.')).toBeInTheDocument();
  });

  it('explains how the code is handled from the info icon, also to people who cannot connect', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['project.view']);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(within(section).getByRole('button', { name: 'How your code is handled' }));
    const dialog = await screen.findByRole('dialog', { name: 'Your source code is not saved' });
    expect(within(dialog).getByText(/downloaded temporarily for one analysis, then deleted/)).toBeInTheDocument();
    expect(within(dialog).getByText(/^\.env files, private keys/)).toBeInTheDocument();
    expect(within(dialog).getByText(/^Images, videos/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('shows the repository, branch, commits, analysis and files', async () => {
    vi.mocked(endpoints.repositories).mockResolvedValue([repository()]);
    const files = vi.spyOn(endpoints, 'snapshotFiles').mockResolvedValue({
      items: [{ id: 'f1', path: 'app/payments/service.py', language: 'Python', size_bytes: 2048, blob_sha: 'abc', redactions: 1 }], total: 1,
    });
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    expect(await within(section).findByText('acme/payments')).toBeInTheDocument();
    expect(within(section).getByText('Private')).toBeInTheDocument();
    expect(within(section).getByText('Analysed')).toBeInTheDocument();
    expect(within(section).getByText('2222222')).toBeInTheDocument(); // current commit on the branch
    expect(within(section).getByText('1111111')).toBeInTheDocument(); // last analysed commit
    expect(within(section).getByText('2 secrets found')).toBeInTheDocument();
    expect(within(section).getByText('Python 100 · YAML 20')).toBeInTheDocument();
    expect(within(section).getByText('1 connected repository')).toBeInTheDocument();

    await user.click(within(section).getByRole('button', { name: 'View analysed files of acme/payments' }));
    const dialog = await screen.findByRole('dialog', { name: 'Files of acme/payments at 1111111' });
    expect(await within(dialog).findByText('app/payments/service.py')).toBeInTheDocument();
    expect(files).toHaveBeenCalledWith('s1', '', 0, 25);
  });

  it('cannot connect when the GitHub App is not configured, and offers no token option', async () => {
    vi.spyOn(endpoints, 'githubStatus').mockResolvedValue(status({ app_configured: false }));
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(await within(section).findByRole('button', { name: 'Connect GitHub repository' }));
    const dialog = await screen.findByRole('dialog', { name: 'Connect GitHub repository' });
    expect(await within(dialog).findByText(/GitHub App is not configured on this server yet/)).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /Access token/ })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: 'Connect GitHub' })).not.toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Connect' })).toBeDisabled();
  });

  it('connects through the GitHub App: signs in to GitHub, links the existing installation, then connects a chosen repository', async () => {
    vi.spyOn(endpoints, 'githubStatus').mockResolvedValue(status({ app_configured: true }));
    const installations = vi.mocked(endpoints.githubInstallations);
    installations.mockResolvedValue([]);
    vi.spyOn(endpoints, 'signInToLinkGitHub').mockResolvedValue({ url: 'https://github.com/login/oauth/authorize?state=st', state: 'st' });
    const install = vi.spyOn(endpoints, 'startGitHubInstallation');
    const link = vi.spyOn(endpoints, 'linkGitHubInstallation').mockImplementation(() => {
      installations.mockResolvedValue([INSTALLATION]);
      return Promise.resolve([INSTALLATION]);
    });
    vi.spyOn(endpoints, 'installationRepositories').mockResolvedValue([
      { github_id: 42, full_name: 'acme/payments', visibility: 'private', default_branch: 'main' },
    ]);
    const connect = vi.spyOn(endpoints, 'connectRepository').mockResolvedValue(repository());
    const open = vi.spyOn(window, 'open').mockReturnValue({} as Window);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(await within(section).findByRole('button', { name: 'Connect GitHub repository' }));
    const dialog = await screen.findByRole('dialog', { name: 'Connect GitHub repository' });
    expect(await within(dialog).findByText(/Connections go through the platform's GitHub App/)).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /Access token/ })).not.toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Connect GitHub' }));
    await waitFor(() => expect(open).toHaveBeenCalledWith('https://github.com/login/oauth/authorize?state=st', expect.anything(), expect.anything()));
    // The popup comes back: only a same-origin message with the matching state is accepted.
    window.dispatchEvent(new MessageEvent('message', {
      origin: 'https://evil.example',
      data: { type: 'github-user-check', code: 'x', state: 'st', installation_id: null, error: null, setup_action: null },
    }));
    window.dispatchEvent(new MessageEvent('message', {
      origin: window.location.origin,
      data: { type: 'github-user-check', code: 'c0de', state: 'st', installation_id: null, error: null, setup_action: null },
    }));
    await waitFor(() => expect(link).toHaveBeenCalledWith('p1', { code: 'c0de', state: 'st' }));
    expect(install).not.toHaveBeenCalled(); // already installed: no "Update access" step on GitHub

    await user.click(await within(dialog).findByRole('combobox', { name: 'Repository' }));
    await user.click(await screen.findByRole('option', { name: 'acme/payments · private' }));
    await user.click(within(dialog).getByRole('checkbox', { name: /I am authorised/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Connect' }));
    await waitFor(() => expect(connect).toHaveBeenCalledWith('p1', {
      installation_id: 7, repository: 'acme/payments', branch: '',
    }));
    open.mockRestore();
  });

  it('offers to install the App on GitHub when it is not installed anywhere the person can use', async () => {
    vi.spyOn(endpoints, 'githubStatus').mockResolvedValue(status({ app_configured: true }));
    const installations = vi.mocked(endpoints.githubInstallations);
    installations.mockResolvedValue([]);
    vi.spyOn(endpoints, 'signInToLinkGitHub').mockResolvedValue({ url: 'https://github.com/login/oauth/authorize?state=s1', state: 's1' });
    vi.spyOn(endpoints, 'startGitHubInstallation').mockResolvedValue({ url: 'https://github.com/apps/x/installations/new?state=s2', state: 's2' });
    const link = vi.spyOn(endpoints, 'linkGitHubInstallation')
      .mockRejectedValueOnce(new ApiError(404, 'not_found', 'Install it on GitHub first.', { github_login: 'other-account' }, null))
      .mockImplementationOnce(() => {
        installations.mockResolvedValue([INSTALLATION]);
        return Promise.resolve([INSTALLATION]);
      });
    vi.spyOn(endpoints, 'installationRepositories').mockResolvedValue([]);
    const open = vi.spyOn(window, 'open').mockReturnValue({} as Window);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(await within(section).findByRole('button', { name: 'Connect GitHub repository' }));
    const dialog = await screen.findByRole('dialog', { name: 'Connect GitHub repository' });
    await user.click(await within(dialog).findByRole('button', { name: 'Connect GitHub' }));
    await waitFor(() => expect(open).toHaveBeenCalledTimes(1));
    window.dispatchEvent(new MessageEvent('message', {
      origin: window.location.origin,
      data: { type: 'github-user-check', code: 'c1', state: 's1', installation_id: null, error: null, setup_action: null },
    }));
    // The account that signed in is named, in case it is the wrong one.
    expect(await within(dialog).findByText('other-account')).toBeInTheDocument();
    expect(within(dialog).getByText(/switch account on github.com/)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Install on GitHub' }));
    await waitFor(() => expect(open).toHaveBeenLastCalledWith('https://github.com/apps/x/installations/new?state=s2', expect.anything(), expect.anything()));
    window.dispatchEvent(new MessageEvent('message', {
      origin: window.location.origin,
      data: { type: 'github-user-check', code: 'c2', state: 's2', installation_id: '7', error: null, setup_action: 'install' },
    }));
    await waitFor(() => expect(link).toHaveBeenLastCalledWith('p1', { installation_id: 7, code: 'c2', state: 's2' }));
    await waitFor(() => expect(within(dialog).queryByText('other-account')).not.toBeInTheDocument());
    expect(await within(dialog).findByRole('button', { name: 'Install on another account' })).toBeInTheDocument();
    open.mockRestore();
  });

  const startLinking = async () => {
    vi.spyOn(endpoints, 'githubStatus').mockResolvedValue(status({ app_configured: true }));
    vi.mocked(endpoints.githubInstallations).mockResolvedValue([]);
    vi.spyOn(endpoints, 'signInToLinkGitHub').mockResolvedValue({ url: 'https://github.com/login/oauth/authorize?state=st', state: 'st' });
    const link = vi.spyOn(endpoints, 'linkGitHubInstallation');
    const popup = { closed: false, close: vi.fn(() => { popup.closed = true; }) };
    const open = vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(await within(section).findByRole('button', { name: 'Connect GitHub repository' }));
    const dialog = await screen.findByRole('dialog', { name: 'Connect GitHub repository' });
    await user.click(await within(dialog).findByRole('button', { name: 'Connect GitHub' }));
    expect(await within(dialog).findByText(/Waiting for you to finish on GitHub/)).toBeInTheDocument();
    return { user, section, dialog, popup, open, link };
  };

  it('stops waiting when the GitHub window is closed without finishing', async () => {
    const { dialog, popup, open, link } = await startLinking();
    popup.closed = true; // the person closed the window, or left with GitHub's own Cancel
    expect(await within(dialog).findByText(/The GitHub window was closed before you finished/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(within(dialog).queryByText(/Waiting for you to finish on GitHub/)).not.toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Connect GitHub' })).toBeEnabled();
    expect(link).not.toHaveBeenCalled();
    open.mockRestore();
  });

  it('cancelling the sign-in closes the GitHub window; closing the dialog leaves no error behind', async () => {
    const { user, section, dialog, popup, open } = await startLinking();
    await user.click(within(dialog).getByRole('button', { name: 'Cancel sign-in' }));
    expect(popup.close).toHaveBeenCalled();
    expect(await within(dialog).findByText('The GitHub sign-in was cancelled.')).toBeInTheDocument();
    expect(within(dialog).queryByText(/Waiting for you to finish on GitHub/)).not.toBeInTheDocument();

    // Start again, then close the whole dialog while waiting.
    popup.closed = false;
    await user.click(within(dialog).getByRole('button', { name: 'Connect GitHub' }));
    expect(await within(dialog).findByText(/Waiting for you to finish on GitHub/)).toBeInTheDocument();
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Connect GitHub repository' })).not.toBeInTheDocument());
    expect(popup.close).toHaveBeenCalledTimes(2);

    await user.click(within(section).getByRole('button', { name: 'Connect GitHub repository' }));
    const again = await screen.findByRole('dialog', { name: 'Connect GitHub repository' });
    expect(await within(again).findByRole('button', { name: 'Connect GitHub' })).toBeEnabled();
    expect(within(again).queryByText(/cancelled/)).not.toBeInTheDocument();
    expect(within(again).queryByText(/Waiting for you to finish on GitHub/)).not.toBeInTheDocument();
    open.mockRestore();
  });

  it('re-analyses, shows history and disconnects with a reason', async () => {
    vi.mocked(endpoints.repositories).mockResolvedValue([repository()]);
    const analyse = vi.spyOn(endpoints, 'analyseRepository').mockResolvedValue(snapshot({ id: 's2', commit_sha: SHA2 }));
    vi.spyOn(endpoints, 'repositorySnapshots').mockResolvedValue([
      snapshot({ id: 's2', commit_sha: SHA2, mode: 'incremental', changed_files: 3, reused_files: 117, deleted_files: 1 }),
      snapshot({ superseded_at: '2026-12-21T10:00:00Z', details_purged_at: '2026-12-22T10:00:00Z' }),
    ]);
    const disconnect = vi.spyOn(endpoints, 'disconnectRepository').mockResolvedValue(repository({ status: 'disconnected' }));
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });

    await user.click(await within(section).findByRole('button', { name: 'Analyse latest commit' }));
    expect(analyse).toHaveBeenCalledWith('r1');

    await user.click(within(section).getByRole('button', { name: 'History' }));
    const history = await screen.findByRole('dialog', { name: 'Analysis history of acme/payments' });
    expect(await within(history).findByText('Superseded')).toBeInTheDocument();
    expect(within(history).getByText('Changes only: 3 read, 117 unchanged, 1 removed')).toBeInTheDocument();
    expect(within(history).getByText('Details removed')).toBeInTheDocument();
    await user.click(within(history).getByRole('button', { name: 'Close' }));

    await user.click(await within(section).findByRole('button', { name: 'Disconnect acme/payments' }));
    const dialog = await screen.findByRole('dialog', { name: 'Disconnect acme/payments?' });
    const go = within(dialog).getByRole('button', { name: 'Disconnect' });
    await user.type(within(dialog).getByRole('textbox', { name: 'Reason' }), 'short');
    expect(go).toBeDisabled();
    await user.type(within(dialog).getByRole('textbox', { name: 'Reason' }), ' - moved to monorepo');
    await user.click(go);
    expect(disconnect).toHaveBeenCalledWith('r1', 'short - moved to monorepo');
  });

  it('warns when the branch moved on, checks for updates and follows a background analysis', async () => {
    const repos = vi.mocked(endpoints.repositories);
    repos.mockResolvedValue([repository({ stale: true })]);
    const check = vi.spyOn(endpoints, 'checkRepository').mockResolvedValue(repository({ stale: true }));
    vi.spyOn(endpoints, 'analyseRepository').mockImplementation(() => {
      repos.mockResolvedValue([repository({ latest_snapshot: snapshot({ id: 's2', commit_sha: SHA2, status: 'running' }) })]);
      return Promise.resolve(snapshot({ id: 's2', commit_sha: SHA2, status: 'queued' }));
    });
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    expect(await within(section).findByText(/New commits on main since the last analysis \(now at 2222222, analysed 1111111\)/)).toBeInTheDocument();
    await user.click(within(section).getByRole('button', { name: 'Check for updates' }));
    expect(check).toHaveBeenCalledWith('r1');
    await user.click(within(section).getByRole('button', { name: 'Analyse latest commit' }));
    expect(await within(section).findByText(/Analysing commit 2222222 in the background/)).toBeInTheDocument();
    expect(within(section).getByRole('button', { name: 'Analysing…' })).toBeDisabled();
    // The section looks again while the analysis runs, and shows the result when it is done.
    repos.mockResolvedValue([repository({ current_snapshot: snapshot({ id: 's2', commit_sha: SHA2 }), latest_snapshot: snapshot({ id: 's2', commit_sha: SHA2 }) })]);
    await waitFor(() => expect(within(section).queryByText(/in the background/)).not.toBeInTheDocument(), { timeout: 5000 });
  });

  it('shows the code index: routes, rules and dependencies with file and line', async () => {
    vi.mocked(endpoints.repositories).mockResolvedValue([repository()]);
    const symbols = vi.spyOn(endpoints, 'snapshotSymbols').mockResolvedValue({
      items: [{ path: 'src/payments/service.py', line: 2, kind: 'rule', name: 'MAX_TRANSFER_SAR', detail: '20000', language: 'Python' }],
      total: 1,
    });
    vi.spyOn(endpoints, 'snapshotDependencies').mockResolvedValue({
      items: [{ manifest_path: 'requirements.txt', ecosystem: 'pypi', name: 'fastapi', version: '==0.115.0' }], total: 1,
    });
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    await user.click(await within(section).findByRole('button', { name: 'View the code index of acme/payments' }));
    const dialog = await screen.findByRole('dialog', { name: /Code index of acme\/payments at 1111111/ });
    expect(symbols).toHaveBeenCalledWith('s1', 'route', '', 0, 25);
    await user.click(within(dialog).getByRole('tab', { name: 'Business rules (3)' }));
    expect(await within(dialog).findByText('MAX_TRANSFER_SAR')).toBeInTheDocument();
    expect(within(dialog).getByText('src/payments/service.py:2')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('tab', { name: 'Dependencies (9)' }));
    expect(await within(dialog).findByText('fastapi')).toBeInTheDocument();
  });

  it('shows disconnected repositories without actions, and hides actions from non-managers', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['project.view']);
    vi.mocked(endpoints.repositories).mockResolvedValue([
      repository(), repository({ id: 'r0', full_name: 'acme/legacy', status: 'disconnected' }),
    ]);
    renderApp('/projects/p1?tab=current-system');
    const section = await screen.findByRole('region', { name: 'Source code' });
    expect(await within(section).findByText('acme/legacy')).toBeInTheDocument();
    expect(within(section).getByText('Disconnected')).toBeInTheDocument();
    expect(within(section).queryByRole('button', { name: 'Connect GitHub repository' })).not.toBeInTheDocument();
    expect(within(section).queryByRole('button', { name: 'Analyse latest commit' })).not.toBeInTheDocument();
    expect(within(section).queryByRole('button', { name: 'Check for updates' })).not.toBeInTheDocument();
    expect(within(section).queryByRole('button', { name: /Disconnect/ })).not.toBeInTheDocument();
    expect(within(section).getAllByRole('button', { name: 'History' })).toHaveLength(2);
  });
});
