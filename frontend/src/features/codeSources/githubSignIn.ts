import { ApiError } from '../../shared/api/errors';

/** Messages between the GitHub sign-in popup (GitHubCallbackPage) and the connect dialog. Same
 * origin only: a BroadcastChannel, plus window.opener when GitHub keeps it. */
export const CHANNEL = 'ai-sdlc.github-user-check';
export const MESSAGE_TYPE = 'github-user-check';

export interface SignInMessage {
  type: typeof MESSAGE_TYPE;
  code: string | null;
  state: string | null;
  error: string | null;
  /** Set when GitHub returns from installing the App. */
  installation_id: string | null;
  setup_action: string | null;
}

export interface Verification {
  code: string;
  state: string;
  /** Present when GitHub returns from installing the App (untrusted until the server checks). */
  installationId?: number;
}

const failure = (message: string) => new ApiError(0, 'github_sign_in', message, null, null);

/** How often to check whether the person closed the GitHub window, and how long to wait after it
 * closes for a message that may still be on its way. */
const CLOSED_POLL_MS = 500;
const CLOSED_GRACE_MS = 1500;
export const CLOSED_MESSAGE = 'The GitHub window was closed before you finished. Try again when you are ready.';

/** Opens GitHub's sign-in in a popup and resolves with its one-time code once the popup reports
 * back for this `state`. The wait ends when the popup is closed without finishing, or when
 * `signal` aborts (which also closes the popup). The state also expires on the server after ten
 * minutes. */
export function signInWithGitHub(url: string, state: string, signal: AbortSignal): Promise<Verification> {
  const popup = window.open(url, 'github-user-check', 'popup,width=640,height=760');
  if (!popup) {
    return Promise.reject(failure('Your browser blocked the GitHub sign-in window. Allow pop-ups for this site and try again.'));
  }
  return new Promise<Verification>((resolve, reject) => {
    const channel = typeof BroadcastChannel === 'undefined' ? undefined : new BroadcastChannel(CHANNEL);
    const timer = window.setTimeout(() => finish(undefined, 'The GitHub sign-in took too long. Try again.'), 10 * 60 * 1000);
    let closedTimer: number | undefined;
    // GitHub's install page can be left with its own Cancel or by closing the window; neither
    // comes back to the platform, so watch the window itself.
    const poll = window.setInterval(() => {
      if (!popup.closed || closedTimer !== undefined) return;
      window.clearInterval(poll);
      closedTimer = window.setTimeout(() => finish(undefined, CLOSED_MESSAGE), CLOSED_GRACE_MS);
    }, CLOSED_POLL_MS);
    const onAbort = () => {
      if (!popup.closed) popup.close();
      finish(undefined, 'The GitHub sign-in was cancelled.');
    };

    function finish(value?: Verification, error?: string) {
      window.clearTimeout(timer);
      window.clearInterval(poll);
      window.clearTimeout(closedTimer);
      window.removeEventListener('message', onWindowMessage);
      channel?.close();
      signal.removeEventListener('abort', onAbort);
      if (value) resolve(value);
      else reject(failure(error ?? 'The GitHub sign-in did not complete.'));
    }
    function handle(data: unknown) {
      const message = data as Partial<SignInMessage> | null;
      if (!message || message.type !== MESSAGE_TYPE || message.state !== state) return;
      if (message.setup_action === 'request') {
        finish(undefined, 'GitHub sent an installation request to the organisation owners. Connect GitHub again once they approve it.');
      } else if (message.error || !message.code) {
        finish(undefined, 'The GitHub sign-in was cancelled or refused.');
      } else {
        const id = Number(message.installation_id);
        finish({ code: message.code, state, installationId: Number.isSafeInteger(id) && id > 0 ? id : undefined });
      }
    }
    function onWindowMessage(event: MessageEvent) {
      if (event.origin === window.location.origin) handle(event.data);
    }

    window.addEventListener('message', onWindowMessage);
    if (channel) channel.onmessage = (event: MessageEvent) => handle(event.data);
    signal.addEventListener('abort', onAbort);
  });
}
