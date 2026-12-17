// A small stateful stand-in for the Library Assistant's personalization server and for the
// Sefaria profile call that saves the assistant's on/off switch, so the settings stories need
// neither a real model nor real user data, and a run never changes the test account.
//
// The assistant's side follows the server's contract: POST <base>/v2/personalization/settings
// with { userId, action, ...fields } answers the whole state { instructions, profile, ... };
// edit_profile also answers { edit: { status, reason } }; too many writes in a row
// answers 429 { error: "quota" }; a text over the limit answers 400 { error: "too_long", max }.
// The Sefaria side is POST /api/profile (form field "json").
import { BrowserContext, Route } from '@playwright/test';

export const MAX_INSTRUCTIONS = 300;
/** Long enough to read "Saving changes…" / "Updating…" before the answer arrives. */
const SLOW_MS = 1500;

const WRITES = new Set(['toggle', 'set_instructions', 'clear_profile', 'edit_profile']);

export type Author = 'la' | 'you_la' | 'you';

export class AssistantSettingsFake {
  instructions = { text: '', enabled: true, updatedAt: null as string | null };
  profile = {
    text: '# Interests\nTalmud and Jewish law',
    enabled: true,
    updatedAt: new Date(Date.now() - 60 * 60 * 1000).toISOString() as string | null,
    updatedBy: 'la' as string | null,
    revision: 1,
  };
  /** 'unreachable': the assistant's server does not answer. */
  assistantServer: 'ok' | 'unreachable' = 'ok';
  /** Every write is answered 429. */
  tooManyChanges = false;
  /** The next edit_profile is refused. */
  refuseNextEdit = false;
  /** POST /api/profile (the assistant on/off switch) fails. */
  accountSaveFails = false;
  /** What the page sent, in order. */
  readonly calls: { action: string; body: any }[] = [];
  /** POSTs to /api/profile, as the settings objects the page sent. */
  readonly accountSaves: any[] = [];

  callsTo(action: string) {
    return this.calls.filter((c) => c.action === action);
  }

  setProfile(text: string, updatedBy: Author | null = 'la') {
    this.profile.text = text;
    this.profile.updatedAt = text ? new Date().toISOString() : null;
    this.profile.updatedBy = text ? updatedBy : null;
    this.profile.revision += 1;
  }

  private state() {
    return {
      instructions: { ...this.instructions },
      profile: { ...this.profile, sections: [] },
      labEnabled: false,
      testing: { showPlainResponse: false, updateEveryMessage: false },
    };
  }

  private handle(action: string, body: any): { status: number; json: any; delayMs?: number } {
    if (WRITES.has(action) && this.tooManyChanges) return { status: 429, json: { error: 'quota' } };
    switch (action) {
      case 'get':
        return { status: 200, json: this.state() };
      case 'set_instructions': {
        const text = typeof body.text === 'string' ? body.text.trim() : null;
        if (text === null) return { status: 400, json: { error: 'bad_request' } };
        if (text.length > MAX_INSTRUCTIONS) return { status: 400, json: { error: 'too_long', max: MAX_INSTRUCTIONS } };
        this.instructions.text = text;
        this.instructions.updatedAt = new Date().toISOString();
        return { status: 200, json: this.state() };
      }
      case 'toggle': {
        if (!['profile', 'instructions'].includes(body.target) || typeof body.enabled !== 'boolean')
          return { status: 400, json: { error: 'bad_request' } };
        (body.target === 'profile' ? this.profile : this.instructions).enabled = body.enabled;
        return { status: 200, json: this.state() };
      }
      case 'clear_profile':
        this.setProfile('');
        return { status: 200, json: this.state() };
      case 'edit_profile': {
        const request = typeof body.request === 'string' ? body.request.trim() : '';
        if (!request) return { status: 400, json: { error: 'bad_request' } };
        if (this.refuseNextEdit) {
          this.refuseNextEdit = false;
          return {
            status: 200,
            json: { ...this.state(), edit: { status: 'refused', reason: 'not_specific' } },
            delayMs: SLOW_MS,
          };
        }
        const before = this.profile.text ? this.profile.text + '\n\n' : '';
        this.setProfile(`${before}# Requested change\n${request}`, 'you_la');
        return { status: 200, json: { ...this.state(), edit: { status: 'applied', reason: null } }, delayMs: SLOW_MS };
      }
      default:
        return { status: 400, json: { error: 'bad_request' } };
    }
  }

  /** Answers both calls for every page of the context, including pages opened later. */
  async install(context: BrowserContext): Promise<void> {
    await context.route(/\/v2\/personalization\/settings$/, (route) => this.onAssistant(route));
    await context.route(/\/api\/profile$/, (route) => this.onAccount(route));
  }

  private cors(route: Route) {
    const origin = route.request().headers()['origin'] || '*';
    return {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'content-type',
      'access-control-allow-methods': 'POST, OPTIONS',
    };
  }

  private async onAssistant(route: Route) {
    const request = route.request();
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: this.cors(route) });
    if (this.assistantServer === 'unreachable') return route.abort('failed');
    const body = request.postDataJSON() || {};
    this.calls.push({ action: body.action, body });
    const answer = this.handle(body.action, body);
    if (answer.delayMs) await new Promise((resolve) => setTimeout(resolve, answer.delayMs));
    return route.fulfill({
      status: answer.status,
      contentType: 'application/json',
      headers: { ...this.cors(route), 'cache-control': 'no-store' },
      body: JSON.stringify(answer.json),
    });
  }

  private async onAccount(route: Route) {
    const request = route.request();
    if (request.method() !== 'POST') return route.fallback();
    const form = new URLSearchParams(request.postData() || '');
    let sent: any = null;
    try {
      sent = JSON.parse(form.get('json') || 'null');
    } catch (e) {
      // not a settings save: nothing to record
    }
    this.accountSaves.push(sent);
    await new Promise((resolve) => setTimeout(resolve, SLOW_MS));
    if (this.accountSaveFails) {
      return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: 'failed' }) });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  }
}
