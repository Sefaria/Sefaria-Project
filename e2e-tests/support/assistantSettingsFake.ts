// A small stateful stand-in for the Library Assistant's personalization server and for the
// Sefaria profile call that saves the assistant's on/off switch, so the settings stories need
// neither a real model nor real user data, and a run never changes the test account.
//
// The assistant's side follows the server's contract: POST <base>/v2/personalization/settings
// with { userId, action, ...fields } answers the whole state { instructions, profile, ... };
// edit_profile also answers { edit: { status, reason } }; too many writes in a row
// answers 429 { error: "quota" }; a text over the limit answers 400 { error: "too_long", max }.
// The Sefaria side is POST /api/profile (form field "json").
//
// The answers to the calls that show an in-flight state ("Saving changes…", "Updating…") are held
// until a step releases them (releaseHeld), so a step can see that state for as long as it needs,
// with no sleep that a slow machine could outlast.
import { BrowserContext, Page, Route } from '@playwright/test';

export const MAX_INSTRUCTIONS = 300;
/** The page saves Instructions this long after typing stops (INSTRUCTIONS_SAVE_MS in LibraryAssistantSettings.jsx). */
export const INSTRUCTIONS_SAVE_MS = 800;

const WRITES = new Set(['toggle', 'set_instructions', 'clear_profile', 'edit_profile']);

export type Author = 'la' | 'you_la' | 'you';
/** What the page posts to /api/profile. */
export type AccountSave = { settings?: Record<string, unknown> };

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
  /** Calls to the assistant's server that have reached the fake, answered or not (see sentActions). */
  arrived = 0;
  /** What the page sent, in order. */
  readonly calls: { action: string; body: any }[] = [];
  /** POSTs to /api/profile, as the settings objects the page sent. */
  readonly accountSaves: AccountSave[] = [];
  /** Answers waiting for releaseHeld(). */
  private held: (() => void)[] = [];

  /** Lets every held answer go. Answers that arrive later are held again. */
  releaseHeld(): void {
    const waiting = this.held;
    this.held = [];
    waiting.forEach((release) => release());
  }

  private hold(): Promise<void> {
    return new Promise((resolve) => this.held.push(resolve));
  }

  /** The actions the page has sent to the assistant's server, in this tab and across its reloads, read
   *  in the page itself, so a step can tell that nothing was sent without waiting for the network. */
  static async sentActions(page: Page): Promise<string[]> {
    return page.evaluate(() => JSON.parse(sessionStorage.getItem('laSentActions') || '[]'));
  }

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
      // The page reads only `text` (it parses the sections itself), so the fake leaves `sections` empty.
      profile: { ...this.profile, sections: [] },
      labEnabled: false,
      testing: { showPlainResponse: false, updateEveryMessage: false },
    };
  }

  private handle(action: string, body: any): { status: number; json: any; held?: boolean } {
    // Held like the other in-flight answers: a switch shows the reader's choice until its refusal arrives and then
    // turns back, so the step that flips it can see the flip before the refusal undoes it.
    if (WRITES.has(action) && this.tooManyChanges) return { status: 429, json: { error: 'quota' }, held: true };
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
            held: true,
          };
        }
        const before = this.profile.text ? this.profile.text + '\n\n' : '';
        this.setProfile(`${before}# Requested change\n${request}`, 'you_la');
        return { status: 200, json: { ...this.state(), edit: { status: 'applied', reason: null } }, held: true };
      }
      default:
        return { status: 400, json: { error: 'bad_request' } };
    }
  }

  /** Answers both calls for every page of the context, including pages opened later. */
  async install(context: BrowserContext): Promise<void> {
    // Records each personalization call's action in the tab as it is made (see sentActions). Kept in
    // sessionStorage, so the record survives a reload.
    await context.addInitScript(() => {
      const w = window as any;
      const original = w.fetch;
      w.fetch = function (input: any, init?: any) {
        try {
          const url = String((input && input.url) || input);
          if (/\/v2\/personalization\/settings$/.test(url)) {
            const sent = JSON.parse(sessionStorage.getItem('laSentActions') || '[]');
            sent.push(JSON.parse(init.body).action);
            sessionStorage.setItem('laSentActions', JSON.stringify(sent));
          }
        } catch (e) {
          // not a call to record
        }
        return original.apply(this, arguments as any);
      };
    });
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
    this.arrived += 1;
    if (this.assistantServer === 'unreachable') return route.abort('failed');
    const body = request.postDataJSON() || {};
    this.calls.push({ action: body.action, body });
    const answer = this.handle(body.action, body);
    if (answer.held) await this.hold();
    return this.fulfill(route, {
      status: answer.status,
      contentType: 'application/json',
      headers: { ...this.cors(route), 'cache-control': 'no-store' },
      body: JSON.stringify(answer.json),
    });
  }

  /** A held answer may outlive its page (the story ended): then there is nobody to answer. */
  private async fulfill(route: Route, response: Parameters<Route['fulfill']>[0]): Promise<void> {
    try {
      await route.fulfill(response);
    } catch (e) {
      if (!/closed|already handled/i.test(String(e))) throw e;
    }
  }

  private async onAccount(route: Route) {
    const request = route.request();
    if (request.method() !== 'POST') return route.fallback();
    const form = new URLSearchParams(request.postData() || '');
    let sent: AccountSave | null = null;
    try {
      sent = JSON.parse(form.get('json') || 'null');
    } catch (e) {
      sent = null;
    }
    // Not a settings save: refused, and never passed on to the real server (the test account stays as it is).
    if (!sent || typeof sent !== 'object') {
      return this.fulfill(route, { status: 400, contentType: 'application/json', body: '{"error":"bad_request"}' });
    }
    this.accountSaves.push(sent);
    await this.hold();
    if (this.accountSaveFails) {
      return this.fulfill(route, {
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ error: 'failed' }),
      });
    }
    return this.fulfill(route, { status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  }
}
