/**
 * Developer Settings once set up: the profile card, projects with their keys, the website and "Restrict to website",
 * the project and key limits, and publishing a project.
 */
import {
  READY,
  SSO_NEW,
  button,
  choose,
  cleanup,
  click,
  fakeServer,
  field,
  heading,
  key,
  loadSettings,
  press,
  project,
  projectSection,
  queryButton,
  renderSettings,
  screen,
  settle,
  advance,
  blur,
  focus,
  hover,
  type,
  within,
  en,
} from './developerSettingsTestUtils';

jest.mock('../sefaria/sefaria', () => require('./developerSettingsTestUtils').sefariaMock());
jest.mock('../sefaria/sefariaJquery', () => require('./developerSettingsTestUtils').jqueryMock());
jest.mock('../Misc', () => require('./developerSettingsTestUtils').miscMock());
// The profile card's ProfilePic pulls in the image cropper's CSS, which Jest can't parse.
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));

let server = null;

/* The home page of an account that is set up, with the server holding the same state. */
const openHome = (developer = {}) => {
  const initial = { ...READY, projects: [], ...developer };
  server = fakeServer(initial);
  return renderSettings('developer', initial);
};

const SITE = 'https://daftracker.org';
const SITE_LINK = 'daftracker.org (opens in a new tab)';

// Phones get a second copy of the website link that CSS hides on desktop; jsdom applies no CSS, so skip it.
const desktopSiteLink = (container) =>
  within(container)
    .getAllByRole('link', { name: SITE_LINK })
    .find((a) => !a.classList.contains('devE-phoneOnly'));

beforeEach(() => {
  loadSettings();
  window.scrollTo = jest.fn();
  Element.prototype.scrollIntoView = jest.fn();
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: jest.fn(() => Promise.resolve()) },
    configurable: true,
  });
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  jest.clearAllTimers();
  jest.useRealTimers();
});

describe('the home page', () => {
  it('shows the profile, with the account name and both email addresses', () => {
    openHome({ profile: { ...READY.profile, additionalEmail: 'tova@work.example' } });
    expect(heading('Developer Settings')).toBeTruthy();
    expect(screen.getByText('Tova Levi')).toBeTruthy();
    expect(screen.getByText('tova@example.org')).toBeTruthy();
    expect(screen.getByText('tova@work.example')).toBeTruthy();
    expect(button('Edit profile')).toBeTruthy();
  });

  it('edits the profile in the About you form and comes back, with no message', async () => {
    openHome();
    await click(button('Edit profile'));
    expect(heading('About you')).toBeTruthy();
    // Editing has no terms line, since they were accepted at setup.
    expect(screen.queryByText(/By continuing, you accept/)).toBeNull();
    type(field(/Tell us about yourself/), 'I teach Talmud');
    await click(button('Save'));
    expect(server.sent('POST', 'profile')[0].profile).toEqual(
      expect.objectContaining({ developerName: 'Tova Levi', description: 'I teach Talmud', termsAccepted: true })
    );
    expect(screen.queryByText('Your profile is saved.')).toBeNull();
    expect(heading('Projects and API keys')).toBeTruthy();
  });

  it('goes back from Edit profile without saving', async () => {
    openHome();
    await click(button('Edit profile'));
    await click(button('Cancel'));
    expect(heading('Projects and API keys')).toBeTruthy();
    expect(server.count('POST', 'profile')).toBe(0);
  });

  it.each([
    ['Very technical', 'very'],
    ['Somewhat technical', 'somewhat'],
    ['Not technical', 'not'],
  ])('saves "%s" as what best describes you and reads it back as picked', async (label, level) => {
    openHome();
    await click(button('Edit profile'));
    await choose('What best describes you?', label);
    await click(button('Save'));
    expect(server.sent('POST', 'profile')[0].profile).toEqual(expect.objectContaining({ technicalLevel: level }));
    expect(server.sent('POST', 'profile')[0].profile).not.toHaveProperty('role');
    await click(button('Edit profile'));
    expect(screen.getByRole('button', { name: /What best describes you\?/ }).textContent).toContain(label);
  });

  it('links to the API key article first among the resource links, right before the API docs', () => {
    openHome({ projects: [project(1)] });
    const links = screen.getAllByRole('link', { name: new RegExp(en('developer.common.api_keys_learn.link')) });
    expect(links.length).toBeGreaterThan(0);
    links.forEach((link) => {
      expect(link.getAttribute('href')).toBe(en('developer.common.site_security_learn_more.url'));
      expect(link.getAttribute('target')).toBe('_blank');
      expect(link.nextElementSibling.textContent).toContain(en('developer.common.docs.link'));
    });
  });

  it('links to the API docs and the library download, and to publishing a project', () => {
    openHome({ projects: [project(1)] });
    expect(screen.getAllByRole('link', { name: /Technical documentation/ })[0].getAttribute('href')).toBe(
      'https://developers.sefaria.org/reference/getting-started'
    );
    expect(screen.getAllByRole('link', { name: /Download the library/ })[0].getAttribute('href')).toBe(
      'https://github.com/Sefaria/Sefaria-Export'
    );
    expect(screen.getAllByRole('button', { name: 'Publish a project' }).length).toBeGreaterThan(0);
  });

  it('shows the reset date in UTC, the day the counter resets everywhere', () => {
    const usage = { general: { used: 360000, limit: 1000000, resetsAt: '2027-01-01T00:00:00Z' } };
    openHome({ projects: [project(1, { keys: [key(1)], usage })] });
    expect(screen.getByText('Resets Jan 1')).toBeTruthy();
  });

  it('shows no usage on a project', () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    expect(screen.queryByText(/monthly limit/i)).toBeNull();
    expect(screen.queryByText(/%/)).toBeNull();
  });

  it('shows the monthly usage the API sends, with a chip near the limit', () => {
    const usage = {
      general: { used: 940000, limit: 1000000, resetsAt: '2027-01-02T00:00:00Z' },
      semantic: { used: 10, limit: 100000, resetsAt: '2027-01-02T00:00:00Z' },
    };
    openHome({ projects: [project(1, { keys: [key(1)], usage })] });
    expect(screen.getByText("94% of project's monthly limit")).toBeTruthy();
    expect(screen.getByText('Resets Jan 2')).toBeTruthy();
    const help = screen.getByRole('link', { name: /About monthly limits/ });
    expect(help.getAttribute('href')).toMatch(/^https:\/\/help\.sefaria\.org\//);
    expect(help.getAttribute('target')).toBe('_blank');
    expect(screen.getByText('Almost at the limit')).toBeTruthy();
    expect(screen.queryByText(/Cauldron test settings/i)).toBeNull();
  });

  it('still lets a project at its monthly limit add a key', async () => {
    const usage = { general: { used: 1000000, limit: 1000000, resetsAt: '2027-01-02T00:00:00Z' } };
    openHome({ projects: [project(1, { keys: [key(1)], usage })] });
    expect(screen.getByText('Limit reached')).toBeTruthy();
    expect(button('Add key').getAttribute('aria-disabled')).toBeNull();
    await click(button('Add key'));
    expect(heading(/Create an API key for Project 1/)).toBeTruthy();
  });
});

describe('a new project', () => {
  it('starts from the empty table on an account with no projects', async () => {
    openHome();
    expect(heading('No projects or keys yet')).toBeTruthy();
    expect(queryButton('New project')).toBeNull();
    await click(button('Create a project'));
    expect(heading('New project')).toBeTruthy();
  });

  it('requires a name, what is being built and a description', async () => {
    openHome();
    await click(button('Create a project'));
    await click(button('Continue'));
    expect(field(/Project name/).getAttribute('aria-invalid')).toBe('true');
    expect(field(/Short description/).getAttribute('aria-invalid')).toBe('true');
    expect(screen.getByRole('button', { name: /What are you building\?/ }).getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(field(/Project name/));
    expect(server.count('POST', 'projects')).toBe(0);
  });

  it('limits the description to 150 characters, with a counter', async () => {
    openHome();
    await click(button('Create a project'));
    const description = field(/Short description/);
    type(description, 'Twelve chars');
    expect(screen.getByText('12/150')).toBeTruthy();
    // Counted and capped by character, as the server does: an emoji is one.
    type(description, 'x'.repeat(160));
    expect(description.value.length).toBe(150);
    type(description, '🙂🙂');
    expect(screen.getByText('2/150')).toBeTruthy();
  });

  it('cleans a website down to its domain, and rejects one that is not an address', async () => {
    openHome();
    await click(button('Create a project'));
    const site = field(/^Website/);
    type(site, 'https://www.Example.com/app?x=1');
    blur(site);
    expect(site.value).toBe('example.com');
    type(site, 'not a website');
    blur(site);
    expect(screen.getByText('Invalid website')).toBeTruthy();
  });

  it('creates the project, then offers its first key, which can be skipped', async () => {
    openHome({ projects: [project(1)] });
    await click(button('New project'));
    type(field(/Project name/), '  Daf Tracker ');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
    type(field(/^Website/), 'daftracker.org');
    await click(button('Continue'));
    expect(server.sent('POST', 'projects')).toEqual([
      {
        project: {
          name: 'Daf Tracker',
          purpose: 'personal',
          description: 'Tracks the daf',
          organization: '',
          websiteUrl: 'https://daftracker.org',
          aiAssisted: false,
          visibility: 'private',
        },
      },
    ]);
    expect(heading(/Create an API key for Daf Tracker/)).toBeTruthy();
    await click(button('Skip for now'));
    const section = projectSection('Daf Tracker');
    expect(section.className).toContain('is-new');
    expect(desktopSiteLink(section)).toBeTruthy();
  });

  it('cancels back to the projects without saving', async () => {
    openHome({ projects: [project(1)] });
    await click(button('New project'));
    await click(button('Cancel'));
    expect(heading('Projects and API keys')).toBeTruthy();
    expect(server.count('POST', 'projects')).toBe(0);
  });

  it("keeps the form open with the server's reason when saving fails", async () => {
    openHome({ projects: [project(1)] });
    server.fail('POST', 'projects', 400, 'Give the project a name.');
    await click(button('New project'));
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'Research');
    type(field(/Short description/), 'Tracks the daf');
    await click(button('Continue'));
    expect(screen.getByRole('alert').textContent).toContain('auth.required_field'); // on the field, not the banner
    expect(heading('New project')).toBeTruthy();
    expect(button('Continue').disabled).toBe(false);
  });

  it('is unavailable at the project limit the server sends, saying why', async () => {
    const projects = [project(1), project(2), project(3)];
    openHome({ projects, maxProjects: 3 });
    const newProject = button('New project');
    expect(newProject.getAttribute('aria-disabled')).toBe('true');
    const tip = document.getElementById(newProject.getAttribute('aria-describedby'));
    expect(tip.textContent).toBe(
      'You have reached the maximum of 3 projects. To add another project, delete one no longer in use or email developers@sefaria.org.'
    );
    expect(within(tip).getByRole('link', { name: 'developers@sefaria.org' }).getAttribute('href')).toBe(
      'mailto:developers@sefaria.org'
    );
    await click(newProject);
    expect(heading('Projects and API keys')).toBeTruthy();
  });

  it('on a phone, says it in a line under the header row instead of a tooltip, until a project is deleted', async () => {
    window.matchMedia = () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} });
    try {
      const projects = [project(1), project(2), project(3)];
      openHome({ projects, maxProjects: 3 });
      const note = document.querySelector('.devE-limitNote');
      expect(note.textContent).toMatch(/^You have reached the maximum of 3 projects\./);
      expect(note.getAttribute('role')).toBeNull();
      expect(document.querySelectorAll('[role="tooltip"]').length).toBe(0);
      expect(button('New project').getAttribute('aria-describedby')).toBe(note.id);
      await click(button('More for Project 1'));
      await click(
        within(projectSection('Project 1'))
          .getAllByText('Edit project details')
          .find((el) => el.classList.contains('devE-projMenuItem'))
      );
      await click(button('Delete this project'));
      await click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete project' }));
      expect(document.querySelector('.devE-limitNote')).toBeNull();
      expect(button('New project').getAttribute('aria-disabled')).toBeNull();
    } finally {
      delete window.matchMedia;
    }
  });

  it('on a phone, says to confirm the email in the same line when that is why it is off', () => {
    window.matchMedia = () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} });
    try {
      openHome({ ssoConnected: false, emailVerified: false, projects: [project(1)] });
      const note = document.querySelector('.devE-limitNote');
      expect(note.textContent).toBe('Confirm your email in the banner above to create projects and keys.');
      expect(document.querySelectorAll('[role="tooltip"]').length).toBe(0);
      expect(button('New project').getAttribute('aria-describedby')).toBe(note.id);
      const keyNote = document.getElementById(
        within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }).getAttribute('aria-describedby')
      );
      expect(keyNote.tagName).toBe('P');
      expect(keyNote.textContent).toBe('Confirm your email in the banner above to create projects and keys.');
    } finally {
      delete window.matchMedia;
    }
  });

  it('closes its tooltip with Escape, and shows it again the next time it is focused', async () => {
    openHome({ projects: [project(1), project(2)], maxProjects: 2 });
    const newProject = button('New project');
    const wrap = newProject.closest('.devE-tipWrap');
    focus(newProject);
    await settle();
    press(newProject, 'Escape');
    await settle();
    expect(wrap.classList.contains('is-dismissed')).toBe(true);
    expect(document.activeElement).toBe(newProject);
    focus(button('Edit profile'));
    focus(newProject);
    await settle();
    expect(wrap.classList.contains('is-dismissed')).toBe(false);
  });

  it('allows 10 projects when the server sends no limit', () => {
    const projects = Array.from({ length: 10 }, (_, i) => project(i + 1));
    openHome({ projects, maxProjects: undefined });
    expect(button('New project').getAttribute('aria-disabled')).toBe('true');
    expect(screen.getByText(/maximum of 10 projects/)).toBeTruthy();
  });
});

describe('keys', () => {
  it('lists each key with its name, a masked value and when it was created', () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    const row = screen.getByRole('row', { name: /Key 1/ });
    expect(within(row).getByText('sfr_1_secr••••')).toBeTruthy();
    expect(row.querySelector('td[data-l="Created"]').textContent).toBe('5 Nov 2026');
    expect(screen.queryByText(key(1).value)).toBeNull();
  });

  it('shows and hides a key, naming it in the button', async () => {
    openHome({ projects: [project(1, { keys: [key(1), key(2)] })] });
    await click(button('Show key, Key 1'));
    expect(screen.getByText(key(1).value)).toBeTruthy();
    expect(server.calls()).toContain('POST keys/k1/value');
    expect(screen.queryByText(key(2).value)).toBeNull();
    await click(button('Hide key, Key 1'));
    expect(screen.queryByText(key(1).value)).toBeNull();
    expect(button('Show key, Key 1')).toBeTruthy();
  });

  it('copies a key and says so', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(button('Copy key, Key 1'));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(key(1).value);
    expect(screen.getByText('Copied')).toBeTruthy();
  });

  describe('where the browser has ClipboardItem (Safari)', () => {
    const RealBlob = global.Blob;
    let write;
    let written;

    beforeEach(() => {
      written = null;
      /* The Blob records its parts, so the test can read what was written without a FileReader. */
      global.Blob = function Blob(parts, options) {
        this.parts = parts;
        this.type = options && options.type;
      };
      window.ClipboardItem = class {
        constructor(items) {
          this.items = items;
        }
      };
      write = jest.fn(async ([item]) => {
        const blob = await item.items['text/plain'];
        written = blob.parts.join('');
      });
      Object.defineProperty(navigator, 'clipboard', {
        value: { write, writeText: jest.fn(() => Promise.resolve()) },
        configurable: true,
      });
    });

    afterEach(() => {
      delete window.ClipboardItem;
      delete document.execCommand;
      global.Blob = RealBlob;
    });

    it('starts the clipboard write inside the tap, before the key arrives, and writes the key once it does', async () => {
      openHome({ projects: [project(1, { keys: [key(1)] })] });
      const answer = global.fetch;
      let arrive;
      global.fetch = jest.fn((url, options) =>
        /\/value$/.test(url)
          ? new Promise((resolve) => (arrive = () => resolve(answer(url, options))))
          : answer(url, options)
      );
      await click(button('Copy key, Key 1'));
      expect(write).toHaveBeenCalledTimes(1);
      expect(written).toBeNull();
      arrive();
      await settle();
      expect(written).toBe(key(1).value);
      expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
      expect(screen.getByText('Copied')).toBeTruthy();
      expect(screen.queryByText(key(1).value)).toBeNull();
    });

    it('falls back to writeText when the browser refuses the ClipboardItem write', async () => {
      write.mockImplementation(() => Promise.reject(new Error('NotAllowedError')));
      openHome({ projects: [project(1, { keys: [key(1)] })] });
      await click(button('Copy key, Key 1'));
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(key(1).value);
      expect(screen.getByText('Copied')).toBeTruthy();
    });

    it('copies once the key arrives when the browser refuses a promise in a ClipboardItem', async () => {
      window.ClipboardItem = class {
        constructor() {
          throw new TypeError('ClipboardItem takes no promises here');
        }
      };
      openHome({ projects: [project(1, { keys: [key(1)] })] });
      await click(button('Copy key, Key 1'));
      expect(write).not.toHaveBeenCalled();
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(key(1).value);
      expect(screen.getByText('Copied')).toBeTruthy();
    });

    it('shows the key to copy by hand when every way to copy is refused', async () => {
      write.mockImplementation(() => Promise.reject(new Error('NotAllowedError')));
      navigator.clipboard.writeText.mockImplementation(() => Promise.reject(new Error('denied')));
      document.execCommand = jest.fn(() => false);
      openHome({ projects: [project(1, { keys: [key(1)] })] });
      await click(button('Copy key, Key 1'));
      expect(screen.queryByText('Copied')).toBeNull();
      expect(screen.getByText(key(1).value)).toBeTruthy();
    });

    it('copies nothing and says nothing when the key cannot be fetched', async () => {
      openHome({ projects: [project(1, { keys: [key(1)] })] });
      server.fail('POST', 'keys/k1/value', 500, 'Something went wrong.');
      await click(button('Copy key, Key 1'));
      expect(written).toBeNull();
      expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
      expect(screen.queryByText('Copied')).toBeNull();
      expect(screen.queryByText(key(1).value)).toBeNull();
    });
  });

  it('deletes a key after asking, with no confirmation message after', async () => {
    openHome({ projects: [project(1, { keys: [key(1), key(2)] })] });
    const opener = button('Delete key, Key 1');
    await click(opener);
    const dialog = screen.getByRole('alertdialog', { name: 'Delete Key 1?' });
    expect(within(dialog).getByText(/Anything using this key stops working right away/)).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Cancel' }));
    await click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(server.calls()).toContain('DELETE keys/k1');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.queryByText(/is deleted/)).toBeNull(); // no confirmation message
    expect(queryButton('Delete key, Key 1')).toBeNull();
    expect(button('Delete key, Key 2')).toBeTruthy();
  });

  it('keeps a key when deleting is cancelled, and returns focus to its button', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    const opener = button('Delete key, Key 1');
    opener.focus();
    await click(opener);
    await click(button('Cancel'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
    expect(server.count('DELETE', 'keys/k1')).toBe(0);
  });

  it('shows why a key could not be deleted, and the message can be dismissed', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    server.fail('DELETE', 'keys/k1', 404, 'No such key.');
    await click(button('Delete key, Key 1'));
    await click(button('Delete'));
    expect(screen.getByText('This key no longer exists. Refresh the page to see your keys.')).toBeTruthy();
    await click(
      within(
        screen.getByText('This key no longer exists. Refresh the page to see your keys.').closest('[role="alert"]')
      ).getByRole('button')
    );
    expect(screen.queryByText('This key no longer exists. Refresh the page to see your keys.')).toBeNull();
  });

  it('adds a key to a project, with a short wait before it shows', async () => {
    jest.useFakeTimers();
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }));
    expect(heading(/Create an API key for Project 1/)).toBeTruthy();
    await click(button('Create API key'));
    expect(field(/API key name/).getAttribute('aria-invalid')).toBe('true');
    expect(server.count('POST', 'projects/p1/keys')).toBe(0);
    type(field(/API key name/), ' Server key ');
    await click(button('Create API key'));
    expect(server.sent('POST', 'projects/p1/keys')).toEqual([{ label: 'Server key' }]);
    expect(screen.getByText('Creating your key…')).toBeTruthy();
    await advance(4000);
    const row = screen.getByRole('row', { name: /Server key/ });
    expect(row.className).toContain('is-new');
    // Left off unless asked for: a key used from a server must not be limited to a website.
    expect(server.count('POST', /^keys\//)).toBe(0);
  });

  it('limits the key name to 100 characters', async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }));
    expect(field(/API key name/).getAttribute('maxLength')).toBe('100');
  });

  it('goes back to the projects from the new key form', async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }));
    await click(button('Projects and API keys'));
    expect(heading('Projects and API keys')).toBeTruthy();
  });

  it('is unavailable at the key limit, saying why', async () => {
    const keys = [1, 2, 3, 4, 5].map((n) => key(n));
    openHome({ projects: [project(1, { keys })] });
    const add = within(projectSection('Project 1')).getByRole('button', { name: 'Add key' });
    expect(add.getAttribute('aria-disabled')).toBe('true');
    expect(document.getElementById(add.getAttribute('aria-describedby')).textContent).toBe(
      'You have reached the maximum of 5 keys for this project. To add another key, delete one no longer in use.'
    );
    await click(add);
    expect(heading('Projects and API keys')).toBeTruthy();
  });

  it('follows the key limit the server sends', () => {
    openHome({ projects: [project(1, { keys: [key(1), key(2)] })], maxKeysPerProject: 2 });
    expect(
      within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }).getAttribute('aria-disabled')
    ).toBe('true');
    expect(screen.getByText(/maximum of 2 keys/)).toBeTruthy();
  });
});

describe('Restrict to website', () => {
  it('explains the switch in the column header', async () => {
    openHome({ projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })] });
    const help = button(en('developer.home.keys_table.restrict_tooltip.aria'));
    await click(help);
    expect(screen.getByRole('tooltip').textContent).toContain(
      en('developer.home.keys_table.restrict_tooltip.body').split(' and its')[0]
    );
  });

  it('closes the tip opened by hovering with Escape, leaving focus where it was', async () => {
    openHome({ projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })] });
    const editProfile = button('Edit profile');
    focus(editProfile);
    const tip = button(en('developer.home.keys_table.restrict_tooltip.aria')).closest('.devPocTip');
    hover(tip);
    expect(screen.getByRole('tooltip')).toBeTruthy();
    press(document.body, 'Escape');
    expect(screen.queryByRole('tooltip')).toBeNull();
    expect(document.activeElement).toBe(editProfile);
  });

  it("limits a key to the project's website, and lifts the limit", async () => {
    openHome({ projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })] });
    const toggle = screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) });
    expect(toggle.checked).toBe(false);
    await click(toggle);
    expect(server.sent('POST', 'keys/k1')).toEqual([{ restrictToWebsite: true }]);
    expect(toggle.checked).toBe(true);
    await click(toggle);
    expect(server.sent('POST', 'keys/k1')[1]).toEqual({ restrictToWebsite: false });
    expect(toggle.checked).toBe(false);
  });

  it('asks for the website first when the project has none, then limits the key', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }));
    const dialog = screen.getByRole('dialog', { name: en('developer.common.restrict_to_website.label') });
    const site = within(dialog).getByLabelText('Your website');
    // Focus starts on the title, so a phone's keyboard doesn't open on its own (2026-11-15).
    expect(document.activeElement).toBe(
      screen.getByRole('heading', { name: en('developer.common.restrict_to_website.label') })
    );
    const limit = within(dialog).getByRole('button', { name: en('developer.limit_key_dialog.confirm.button') });
    expect(limit.disabled).toBe(true);
    type(site, 'www.daftracker.org');
    await click(limit);
    expect(server.calls()).toEqual(['POST projects/p1', 'POST keys/k1']);
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(
      expect.objectContaining({ name: 'Project 1', websiteUrl: 'https://www.daftracker.org', visibility: 'private' })
    );
    expect(server.sent('POST', 'keys/k1')).toEqual([{ restrictToWebsite: true }]);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(
      screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }).checked
    ).toBe(true);
  });

  it('refuses a website that is not an address, and sends nothing', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }));
    type(field('Your website'), 'localhost');
    await click(button(en('developer.limit_key_dialog.confirm.button')));
    expect(screen.getByText('Invalid website')).toBeTruthy();
    expect(server.requests).toEqual([]);
  });

  it('closes on Cancel or Escape without saving', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    const toggle = screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) });
    await click(toggle);
    await click(button('Cancel'));
    expect(screen.queryByRole('dialog')).toBeNull();
    await click(toggle);
    press(document.activeElement, 'Escape');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(server.requests).toEqual([]);
    expect(toggle.checked).toBe(false);
  });

  it('keeps Tab inside the window', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }));
    const cancel = button('Cancel');
    cancel.focus();
    press(cancel, 'Tab');
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true);
    expect(document.activeElement).not.toBe(cancel);
  });

  it("shows the server's reason when the limit is refused", async () => {
    openHome({ projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })] });
    server.fail('POST', 'keys/k1', 400, "Add the project's website before restricting a key to it.");
    await click(screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }));
    expect(screen.getByText("Something went wrong and your change wasn't saved. Please try again.")).toBeTruthy(); // the form prevents this, so no copy of its own
  });
});

describe('the project website', () => {
  it('links to the website, or offers to add one', () => {
    openHome({ projects: [project(1, { websiteUrl: SITE }), project(2)] });
    const link = desktopSiteLink(projectSection('Project 1'));
    expect(link.getAttribute('href')).toBe(SITE);
    expect(link.getAttribute('target')).toBe('_blank');
    expect(within(projectSection('Project 2')).getByRole('button', { name: 'Add website' })).toBeTruthy();
    expect(within(projectSection('Project 1')).queryByRole('button', { name: 'Add website' })).toBeNull();
  });

  it('adds a website from the project row', async () => {
    openHome({ projects: [project(1)] });
    await click(button('Add website'));
    const dialog = screen.getByRole('dialog', { name: 'Add your website' });
    type(within(dialog).getByLabelText('Your website'), 'daftracker.org');
    await click(within(dialog).getByRole('button', { name: 'Save website' }));
    expect(server.calls()).toEqual(['POST projects/p1']);
    expect(server.sent('POST', 'projects/p1')[0].project.websiteUrl).toBe(SITE);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(desktopSiteLink(document.body)).toBeTruthy();
  });
});

describe('editing a project', () => {
  const openEdit = async (extra = {}) => {
    openHome({ projects: [project(1, { websiteUrl: 'https://www.daftracker.org', ...extra })] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
  };

  it('opens the form filled in, with the website as its domain', async () => {
    await openEdit({ organization: 'Daf Org' });
    expect(heading('Edit Project 1')).toBeTruthy();
    expect(field(/Project name/).value).toBe('Project 1');
    expect(field(/Organization/).value).toBe('Daf Org');
    expect(field(/Short description/).value).toBe('What project 1 does');
    expect(field(/^Website/).value).toBe('daftracker.org');
  });

  it('saves the project, with no confirmation message after', async () => {
    await openEdit();
    type(field(/Project name/), 'Daf Tracker');
    await click(button('Save project'));
    expect(server.sent('POST', 'projects/p1')).toEqual([
      {
        project: {
          name: 'Daf Tracker',
          purpose: 'personal',
          description: 'What project 1 does',
          organization: '',
          websiteUrl: 'https://daftracker.org',
          aiAssisted: false,
          visibility: 'private',
        },
      },
    ]);
    expect(screen.queryByText(/is saved/)).toBeNull(); // no confirmation message
    expect(projectSection('Daf Tracker')).toBeTruthy();
  });

  it('keeps a published project published', async () => {
    await openEdit({ visibility: 'public', aiAssisted: true });
    await click(button('Save project'));
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(
      expect.objectContaining({ visibility: 'public', aiAssisted: true })
    );
  });

  it('requires the website of a public project and does not save without it', async () => {
    await openEdit({ visibility: 'public', keys: [key(1)] });
    const site = field(/^Website/);
    expect(site.required).toBe(true);
    type(site, '');
    await click(button('Save project'));
    expect(site.getAttribute('aria-invalid')).toBe('true');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(server.count('POST', 'projects/p1')).toBe(0);
  });

  it('keeps the website optional on a private project', async () => {
    await openEdit();
    expect(field(/^Website/).required).toBe(false);
  });

  it("shows the server's refusal of a public project without a website on the website field", async () => {
    await openEdit({ visibility: 'public' });
    server.fail('POST', 'projects/p1', 400, "Add the project's website to make it public.");
    await click(button('Save project'));
    expect(field(/^Website/).getAttribute('aria-invalid')).toBe('true');
    expect(screen.getAllByRole('alert').map((a) => a.id)).toEqual(['devEProjSite-error']);
    expect(heading('Edit Project 1')).toBeTruthy();
  });

  it("keeps the form open with the server's reason when saving fails", async () => {
    await openEdit();
    server.fail('POST', 'projects/p1', 400, 'The website is not a valid web address.');
    await click(button('Save project'));
    expect(screen.getByRole('alert').textContent).toContain('Invalid website');
    expect(heading('Edit Project 1')).toBeTruthy();
  });

  it('removes the website straight away when no key is limited to it', async () => {
    await openEdit({ keys: [key(1)] });
    type(field(/^Website/), '');
    await click(button('Save project'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(server.sent('POST', 'projects/p1')[0].project.websiteUrl).toBe('');
    expect(within(projectSection('Project 1')).getByRole('button', { name: 'Add website' })).toBeTruthy();
  });

  it('warns before removing a website that keys are limited to, naming only those keys', async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true }), key(2), key(3, { restrictToWebsite: true })] });
    type(field(/^Website/), '');
    await click(button('Save project'));
    const dialog = screen.getByRole('alertdialog', { name: 'Remove the website?' });
    expect(within(dialog).getByText('www.daftracker.org')).toBeTruthy();
    expect(
      within(dialog)
        .getAllByRole('listitem')
        .map((li) => li.textContent)
    ).toEqual(['Key 1', 'Key 3']);
    expect(within(dialog).getByText(/allow these keys to be used on any site/)).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Keep the website' }));
    expect(server.count('POST', 'projects/p1')).toBe(0);
  });

  it("removes the website and turns its keys' limit off", async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true })] });
    type(field(/^Website/), '');
    await click(button('Save project'));
    await click(button('Remove the website'));
    expect(server.sent('POST', 'projects/p1')[0].project.websiteUrl).toBe('');
    expect(screen.queryByText(/is saved/)).toBeNull(); // no confirmation message
    const toggle = screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) });
    expect(toggle.checked).toBe(false);
  });

  it("keeps the website but saves the form's other changes", async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true })] });
    type(field(/Short description/), 'A new description');
    type(field(/^Website/), '');
    await click(button('Save project'));
    await click(button('Keep the website'));
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(
      expect.objectContaining({ description: 'A new description', websiteUrl: 'https://www.daftracker.org' })
    );
    expect(
      screen.getByRole('switch', { name: en('developer.home.key.restrict.aria', { key_name: 'Key 1' }) }).checked
    ).toBe(true);
  });
});

describe('changing the website of a project with limited keys', () => {
  // Blind-pass 25+31 (Penina, 2026-12-09)
  const openEdit = async (extra = {}) => {
    openHome({ projects: [project(1, { websiteUrl: 'https://www.daftracker.org', ...extra })] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
  };

  it('asks first, naming the limited keys and the new site', async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true }), key(2)] });
    type(field(/^Website/), 'newsite.org');
    await click(button('Save project'));
    const dialog = screen.getByRole('alertdialog', { name: 'Change the website?' });
    expect(
      within(dialog)
        .getAllByRole('listitem')
        .map((li) => li.textContent)
    ).toEqual(['Key 1']);
    expect(dialog.textContent).toContain(
      en('developer.change_site_dialog.consequence.body', { new_host: 'newsite.org' })
    );
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(server.count('POST', 'projects/p1')).toBe(0);
  });

  it('saves the new website on Change the website', async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true })] });
    type(field(/^Website/), 'newsite.org');
    await click(button('Save project'));
    await click(button('Change the website'));
    expect(server.sent('POST', 'projects/p1')[0].project.websiteUrl).toBe('https://newsite.org');
  });

  it('closes on Cancel without saving, keeping what was typed', async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true })] });
    type(field(/^Website/), 'newsite.org');
    await click(button('Save project'));
    await click(button('Cancel'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(server.count('POST', 'projects/p1')).toBe(0);
    expect(field(/^Website/).value).toBe('newsite.org');
  });

  it("doesn't ask when the website is the same domain, or no key is limited", async () => {
    await openEdit({ keys: [key(1, { restrictToWebsite: true })] });
    type(field(/^Website/), 'https://daftracker.org/');
    await click(button('Save project'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    cleanup();
    await openEdit({ keys: [key(1)] });
    type(field(/^Website/), 'newsite.org');
    await click(button('Save project'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });
});

describe('the website field', () => {
  // Blind-pass 29a (Penina, 2026-12-09)
  const openNew = async () => {
    openHome({ projects: [project(1)] });
    await click(button('New project'));
  };

  it('says only the domain will be saved when a path is dropped', async () => {
    await openNew();
    type(field(/^Website/), 'https://www.parshasheets.org/weekly/builder');
    blur(field(/^Website/));
    expect(field(/^Website/).value).toBe('parshasheets.org');
    expect(document.querySelector('.devE-domainNote').textContent).toBe(
      "We'll save just the domain: parshasheets.org."
    );
    expect(document.querySelector('.devE-domainNote').getAttribute('role')).toBe('status');
  });

  it('says nothing when only https:// or www. is cleaned up, and clears the note on typing', async () => {
    await openNew();
    type(field(/^Website/), 'https://www.parshasheets.org/');
    blur(field(/^Website/));
    expect(document.querySelector('.devE-domainNote').textContent).toBe('');
    type(field(/^Website/), 'parshasheets.org/a');
    blur(field(/^Website/));
    expect(document.querySelector('.devE-domainNote').textContent).not.toBe('');
    type(field(/^Website/), 'x');
    expect(document.querySelector('.devE-domainNote').textContent).toBe('');
  });
});

describe('deleting a project', () => {
  it('names the keys that will stop working, then deletes', async () => {
    openHome({ projects: [project(1, { keys: [key(1), key(2)] }), project(2)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
    await click(button('Delete this project'));
    const dialog = screen.getByRole('alertdialog', { name: /^Delete the project Project 1 ?\?$/ });
    expect(within(dialog).getByText('The following keys will stop working immediately:')).toBeTruthy();
    expect(
      within(dialog)
        .getAllByRole('listitem')
        .map((li) => li.textContent)
    ).toEqual(['Key 1', 'Key 2']);
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Cancel' }));
    await click(within(dialog).getByRole('button', { name: 'Delete project' }));
    expect(server.calls()).toEqual(['DELETE projects/p1']);
    expect(screen.queryByText(/are deleted/)).toBeNull(); // no confirmation message
    expect(projectSection('Project 1')).toBeUndefined();
    expect(projectSection('Project 2')).toBeTruthy();
  });

  it('uses the singular for one key', async () => {
    openHome({ projects: [project(1, { keys: [key(1)] })] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
    await click(button('Delete this project'));
    expect(screen.getByText('The following key will stop working immediately:')).toBeTruthy();
  });

  it("says only that it can't be undone for a project with no keys", async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
    await click(button('Delete this project'));
    const dialog = screen.getByRole('alertdialog');
    expect(within(dialog).getByText("You can't undo this action.")).toBeTruthy();
    expect(within(dialog).queryByRole('listitem')).toBeNull();
  });

  it('keeps the project when cancelled, or with Escape', async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
    await click(button('Delete this project'));
    await click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    await click(button('Delete this project'));
    press(document.activeElement, 'Escape');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(server.requests).toEqual([]);
  });

  it("shows the server's reason when deleting fails", async () => {
    openHome({ projects: [project(1)] });
    server.fail('DELETE', 'projects/p1', 404, 'No such project.');
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Edit project details' }));
    await click(button('Delete this project'));
    await click(button('Delete project'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain(
      'This project no longer exists. Refresh the page to see your projects.'
    );
    expect(heading('Edit Project 1')).toBeTruthy();
  });
});

describe('publishing a project', () => {
  const openPublish = async (extra = {}) => {
    openHome({
      projects: [project(1, { websiteUrl: SITE, keys: [key(1)], ...extra })],
      profile: { ...READY.profile, description: 'I teach Talmud' },
    });
    await click(button('Publish project'));
  };

  it('opens the publish form with the profile and project as summaries to check', async () => {
    await openPublish();
    expect(heading('Publish your project')).toBeTruthy();
    expect(screen.getByText('Very technical')).toBeTruthy();
    expect(screen.getByText('I teach Talmud')).toBeTruthy();
    expect(screen.getByText('What project 1 does')).toBeTruthy();
    // Blind-pass N21 (2026-12-09): the two Edit buttons have distinct accessible names.
    expect(screen.getByRole('button', { name: 'Edit profile' }).textContent).toBe('Edit');
    expect(screen.getByRole('button', { name: 'Edit project details' }).textContent).toBe('Edit');
    expect(screen.getByRole('button', { name: /Which project do you want to publish\?/ }).textContent).toContain(
      'Project 1'
    );
  });

  it('asks for a category before submitting', async () => {
    await openPublish();
    await click(button('Submit for review'));
    expect(screen.getByText('Choose at least one category.')).toBeTruthy();
    expect(document.activeElement).toBe(field('Learning & Study Tools'));
    expect(server.requests).toEqual([]);
  });

  it('opens the project details and asks for the website when the project has none', async () => {
    await openPublish({ websiteUrl: '' });
    const site = field(/^Website/);
    expect(site.required).toBe(true);
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(site.getAttribute('aria-invalid')).toBe('true');
    expect(server.requests).toEqual([]);
  });

  it('submits the project for review, then shows it as submitted', async () => {
    await openPublish();
    await click(field('Learning & Study Tools'));
    await click(field(/I would like to receive Sefaria's developer newsletter/));
    await click(button('Submit for review'));
    expect(server.calls()).toEqual(['POST profile', 'POST projects/p1']);
    expect(server.sent('POST', 'profile')[0].profile).toEqual(
      expect.objectContaining({ developerNews: true, description: 'I teach Talmud', termsAccepted: true })
    );
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(
      expect.objectContaining({ name: 'Project 1', websiteUrl: SITE, visibility: 'public' })
    );
    expect(heading('Your project was submitted for review')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Powered by Sefaria site' })).toBeTruthy();
    await click(button('Back to Developer Settings'));
    const section = projectSection('Project 1');
    // The desktop chip, and the same line under the description for phones (each hidden by CSS on the other).
    expect(within(section).getAllByText('Submitted for review')).toHaveLength(2);
    expect(within(section).queryByRole('button', { name: 'Publish project' })).toBeNull();
  });

  it('sends every Powered by answer with the project', async () => {
    await openPublish();
    type(field('Current role'), ' Teacher ');
    await click(field("Show my name with the project if it's featured"));
    await click(field('Learning & Study Tools'));
    await click(field('Visualization & Data Analysis'));
    type(field('Link to source code'), 'github.com/example/daf');
    await click(document.getElementById('devEShareTool0'));
    await click(document.getElementById('devEShareTool1'));
    type(field(/non-Sefaria technologies/), 'React');
    type(field(/What inspired you/), 'My chavruta');
    await click(screen.getByRole('radio', { name: 'Yes' }));
    await click(screen.getAllByRole('radio', { name: 'Other' })[0]);
    type(field('How many?'), '25000');
    type(field(/Anything else/), 'Thanks');
    await click(field("I've added the Powered by Sefaria logo"));
    await click(field("I've added a link to donate to Sefaria"));
    await click(button('Submit for review'));
    const sent = server.sent('POST', 'projects/p1')[0].project;
    expect(sent.aiAssisted).toBe(true);
    expect(sent.poweredBy).toEqual({
      showName: true,
      currentRole: 'Teacher',
      technicalLevel: 'very',
      categories: ['learning', 'visualization'],
      sourceCode: 'https://github.com/example/daf',
      tools: ['Sefaria API', 'Sefaria MCP'],
      otherTech: 'React',
      inspiration: 'My chavruta',
      monthlyUsers: '25000',
      anythingElse: 'Thanks',
      addedLogo: true,
      addedDonateLink: true,
    });
  });

  it.each([
    ['Somewhat technical', 'somewhat'],
    ['Not technical', 'not'],
  ])('shows and sends "%s" as picked', async (label, level) => {
    openHome({
      projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })],
      profile: { ...READY.profile, technicalLevel: level },
    });
    await click(button('Publish project'));
    expect(screen.getByText(label)).toBeTruthy();
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(server.sent('POST', 'profile')[0].profile.technicalLevel).toBe(level);
    expect(server.sent('POST', 'projects/p1')[0].project.poweredBy.technicalLevel).toBe(level);
  });

  it('reopens with the answers the project was submitted with', async () => {
    await openPublish({
      aiAssisted: false,
      poweredBy: {
        showName: true,
        currentRole: 'Teacher',
        technicalLevel: 'very',
        categories: ['ai'],
        sourceCode: 'https://github.com/example/daf',
        tools: ['Sefaria-Export'],
        otherTech: 'React',
        inspiration: 'My chavruta',
        monthlyUsers: '100',
        anythingElse: 'Thanks',
        addedLogo: false,
        addedDonateLink: true,
      },
    });
    expect(field("Show my name with the project if it's featured").checked).toBe(true);
    expect(field('Current role').value).toBe('Teacher');
    expect(field('AI Projects, Apps, & Other Tools').checked).toBe(true);
    expect(field('Learning & Study Tools').checked).toBe(false);
    expect(field('Link to source code').value).toBe('https://github.com/example/daf');
    expect(document.getElementById('devEShareTool2').checked).toBe(true);
    expect(field(/non-Sefaria technologies/).value).toBe('React');
    expect(screen.getByRole('radio', { name: 'No' }).checked).toBe(true);
    expect(screen.getByRole('radio', { name: 'About 100' }).checked).toBe(true);
    expect(field(/Anything else/).value).toBe('Thanks');
    expect(field("I've added the Powered by Sefaria logo").checked).toBe(false);
    expect(field("I've added a link to donate to Sefaria").checked).toBe(true);
  });

  it('starts "built with AI" from the project and keeps it on submit', async () => {
    await openPublish({ aiAssisted: true });
    expect(screen.getByRole('radio', { name: 'Yes' }).checked).toBe(true);
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(server.sent('POST', 'projects/p1')[0].project.aiAssisted).toBe(true);
  });

  it('leaves "built with AI" unanswered for a project never submitted', async () => {
    await openPublish();
    expect(screen.getByRole('radio', { name: 'Yes' }).checked).toBe(false);
    expect(screen.getByRole('radio', { name: 'No' }).checked).toBe(false);
  });

  it('asks for a valid source code link before submitting', async () => {
    await openPublish();
    await click(field('Learning & Study Tools'));
    type(field('Link to source code'), 'not a link');
    await click(button('Submit for review'));
    expect(field('Link to source code').getAttribute('aria-invalid')).toBe('true');
    expect(server.requests).toEqual([]);
  });

  it("keeps the form with the server's reason when submitting fails", async () => {
    await openPublish();
    server.fail('POST', 'projects/p1', 400, 'The website is not a valid web address.');
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(screen.getAllByRole('alert')[0].textContent).toContain('Invalid website');
    expect(heading('Publish your project')).toBeTruthy();
    expect(button('Submit for review').disabled).toBe(false);
  });

  it('asks to confirm the email when the server refuses an unconfirmed submission', async () => {
    await openPublish();
    server.fail('POST', 'projects/p1', 403, 'Confirm your email address to submit a project to Powered by.');
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(screen.getAllByRole('alert')[0].textContent).toContain(
      'Confirm your email in the banner above to publish projects.'
    );
    expect(heading('Publish your project')).toBeTruthy();
  });

  it('cancels back to the projects', async () => {
    await openPublish();
    await click(button('Cancel'));
    expect(heading('Projects and API keys')).toBeTruthy();
    expect(server.requests).toEqual([]);
  });

  it('starts with a choice of project from "Publish a project"', async () => {
    openHome({ projects: [project(1, { websiteUrl: SITE }), project(2)] });
    await click(screen.getAllByRole('button', { name: 'Publish a project' })[0]);
    expect(heading('Publish your project')).toBeTruthy();
    expect(queryButton('Submit for review')).toBeNull();
    await click(screen.getByRole('button', { name: /Which project do you want to publish\?/ }));
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Project 1',
      'Project 2',
      '+ Create a new project',
    ]);
    await click(screen.getByRole('option', { name: 'Project 1' }));
    expect(button('Submit for review')).toBeTruthy();
  });

  it('submits a project picked from "Publish a project" with its saved "What are you building?"', async () => {
    // Daniel's Cauldron run, 2026-11-19: the form used to ask again, and throw the answer away.
    openHome({
      projects: [project(1, { websiteUrl: SITE, purpose: 'research' })],
      profile: { ...READY.profile, description: 'I teach Talmud' },
    });
    await click(screen.getAllByRole('button', { name: 'Publish a project' })[0]);
    await choose('Which project do you want to publish?', 'Project 1');
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(expect.objectContaining({ purpose: 'research' }));
  });

  it('opens the project details and asks "What are you building?" when the project has no answer yet', async () => {
    openHome({
      projects: [project(1, { websiteUrl: SITE, purpose: null })],
      profile: { ...READY.profile, description: 'I teach Talmud' },
    });
    await click(button('Publish project'));
    await click(field('Learning & Study Tools'));
    await click(button('Submit for review'));
    expect(server.requests).toEqual([]);
    await choose('What are you building?', 'Research');
    await click(button('Submit for review'));
    expect(server.sent('POST', 'projects/p1')[0].project).toEqual(expect.objectContaining({ purpose: 'research' }));
  });

  it('offers no new project in the choice at the project limit', async () => {
    openHome({ projects: [project(1)], maxProjects: 1 });
    await click(screen.getAllByRole('button', { name: 'Publish a project' })[0]);
    await click(screen.getByRole('button', { name: /Which project do you want to publish\?/ }));
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Project 1']);
  });

  it('creates a new project right in the form and sends it for review, with About you already showing', async () => {
    openHome({ projects: [project(1, { websiteUrl: 'https://one.example.org' })] });
    await click(screen.getAllByRole('button', { name: 'Publish a project' })[0]);
    expect(heading('About you')).toBeTruthy();
    expect(screen.queryByText('Tell us more about your project')).toBeNull();
    await choose('Which project do you want to publish?', '+ Create a new project');
    expect(heading('Publish your project')).toBeTruthy();
    expect(field(/Project name/).value).toBe('');
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'Research');
    type(field(/Short description/), 'Tracks the daf');
    type(field(/^Website/), 'daftracker.org');
    await click(document.getElementById('devEShareCat0'));
    await click(button('Create project + submit'));
    expect(server.calls()).toContain('POST projects');
    expect(server.calls()).not.toContain('POST projects/p1');
    expect(server.sent('POST', 'projects')[0].project).toEqual(
      expect.objectContaining({ name: 'Daf Tracker', description: 'Tracks the daf' })
    );
  });
});

describe('Back in Developer Settings', () => {
  const back = async () => {
    window.history.back();
    // jsdom fires popstate on a later task
    await new Promise((r) => setTimeout(r, 20));
    await settle();
  };

  it('goes from Add key back to the projects page', async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }));
    expect(screen.getByText(/Create an API key for/)).toBeTruthy();
    await back();
    expect(screen.queryByText(/Create an API key for/)).toBeNull();
    expect(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' })).toBeTruthy();
  });

  const fillProject = async () => {
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
  };

  it("goes from the new project's key step back to the projects, not to an empty New project form", async () => {
    openHome({ projects: [project(1)] });
    await click(button('New project'));
    await fillProject();
    await click(button('Continue'));
    expect(heading(/Create an API key for Daf Tracker/)).toBeTruthy();
    await back();
    expect(screen.queryByRole('heading', { name: 'New project' })).toBeNull();
    expect(projectSection('Daf Tracker')).toBeTruthy();
    expect(server.count('POST', 'projects')).toBe(1);
  });

  it("goes from the setup key step back to editing the saved project, like the step's own Back", async () => {
    server = fakeServer(SSO_NEW);
    renderSettings('developer', SSO_NEW);
    await click(button('Get started'));
    await choose('What best describes you?', 'Very technical');
    await click(button('Continue'));
    await fillProject();
    await click(button('Continue'));
    expect(heading(/Create an API key for Daf Tracker/)).toBeTruthy();
    await back();
    expect(field(/Project name/).value).toBe('Daf Tracker');
    await click(button('Save and continue'));
    expect(server.count('POST', 'projects')).toBe(1);
    expect(heading(/Create an API key for Daf Tracker/)).toBeTruthy();
  });

  it('leaves a partly filled form without asking', async () => {
    openHome({ projects: [project(1)] });
    await click(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' }));
    type(field(/^API key name/), 'Half typed');
    await back();
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(within(projectSection('Project 1')).getByRole('button', { name: 'Add key' })).toBeTruthy();
  });
});
