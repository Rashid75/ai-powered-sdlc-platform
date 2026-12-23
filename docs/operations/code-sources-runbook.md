# Runbook: GitHub source-code integration

Who does what:
- **Administrators** configure the App and secrets.
- **Project managers** connect, analyse and disconnect repositories.
- **The platform** only reads code.

Nothing in this integration can write to GitHub or approve a requirement.

## 1. Register the GitHub App (administrator, once per GitHub organisation)

1. In GitHub, go to Settings → Developer settings → GitHub Apps → New.
2. Set the URLs:
   - Callback URL: `{APP_PUBLIC_APP_URL}/github/callback`
   - Setup URL: the same address, with "Redirect on update" ticked.
3. Under "Identifying and authorizing users", tick "Request user authorization (OAuth) during
   installation".
4. Set the repository permissions:
   - **Contents: Read-only**
   - **Metadata: Read-only**
   - Nothing else. The platform refuses installations that grant more.
5. Subscribe to the events **Push**, **Installation** and **Installation repositories**. Set a webhook
   secret (random, at least 32 bytes) and the webhook URL `{API}/api/v1/github/webhooks`.
6. Generate a private key and a client secret.
7. Configure the platform:

   | Setting | Where |
   |---|---|
   | `APP_GITHUB_APP_ID`, `APP_GITHUB_APP_CLIENT_ID`, `APP_GITHUB_APP_SLUG` | environment |
   | `APP_SECRET_GITHUB_APP_KEY` (PEM; `\n` escapes allowed) | secrets manager |
   | `APP_SECRET_GITHUB_APP_CLIENT_SECRET` + `APP_SECRET_HOSTS_GITHUB_APP_CLIENT_SECRET=github.com,api.github.com` | secrets manager |
   | `APP_SECRET_GITHUB_WEBHOOK_SECRET` | secrets manager |

Rotation: generate the new key or secret in GitHub, update the secrets manager, restart, then delete
the old key in GitHub. Installation tokens expire within an hour and are never stored, so nothing else
needs revoking.

## 2. Egress

The API needs outbound HTTPS to `api.github.com`, `github.com` and `codeload.github.com` (archives).
Archive downloads are redirected to `codeload.github.com`; that host is allowed by
`APP_GITHUB_DOWNLOAD_HOSTS` (default `codeload.github.com`) and never receives a credential. Use the
equivalent hosts for GitHub Enterprise Server (`APP_GITHUB_API_URL`, `APP_GITHUB_WEB_HOST`,
`APP_GITHUB_DOWNLOAD_HOSTS`). Request this through the firewall change process. Webhooks need inbound HTTPS
from GitHub's published hook IP ranges.

## 3. Common situations

| Symptom | Cause | Action |
|---|---|---|
| Connecting shows GitHub's "Update access" page | The App is already installed on that account | Close it and use "Connect GitHub", which signs in and links the existing installation |
| "The GitHub window was closed before you finished" | The pop-up was closed, or left with GitHub's own Cancel | Try again; nothing was linked |
| Analysis "queued" for a long time | API restarted during the job | It is released after 30 minutes; analyse again |
| "Access revoked" on a repository | App removed from the repository, installation deleted or suspended, repository replaced, or token lost access | Re-link GitHub on the project (Connect GitHub), then "Check access again" |
| "GitHub rate limit reached … try again after" | Shared rate limit used up | Wait for the reset time shown |
| Webhook returns 404 | Webhook secret not configured | Configure `APP_SECRET_GITHUB_WEBHOOK_SECRET` |
| Webhook returns 401 | Secret mismatch | Make GitHub's webhook secret and the platform's match |
| "Secrets found" chip | Credentials committed in the repository | Tell the repository owner to rotate them; the platform removed them before analysis |

## 4. Data and audit

- Retention keeps file and index details for the newest 5 analyses per repository
  (`APP_CODE_KEEP_SNAPSHOT_DETAILS`). Older details are purged automatically; their records stay.
- Every connect, analysis, failure, access change, webhook-driven change, purge and disconnect is in
  the audit trail (`code_repository.*`, `github_installation.*`).
- Logs never contain code. Unexpected errors are logged as type and location only.
- To prove no code is stored, run `tests/test_code_sources.py::test_a_repository_is_connected_analysed_and_indexed_without_storing_code`.
