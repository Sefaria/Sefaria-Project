/**
 * The team, jobs and products pages fetch /api/site-content/{team,jobs,products} when SITE_CONTENT_SOURCE is
 * "sefaria", and Strapi's GraphQL endpoint otherwise. The rendering after the fetch is the same.
 */

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    interfaceLang: 'english',
    is_moderator: false,
    _: (k) => k,
    _getShortInterfaceLang: () => 'en',
  },
}));

jest.mock('../Misc', () => {
  const Sefaria = require('../sefaria/sefaria').default;
  const pick = (v) => (v ? (Sefaria.interfaceLang === 'hebrew' ? v.he || v.en : v.en || v.he) : null);
  return {
    __esModule: true,
    InterfaceText: ({ text, markdown, children }) => pick(markdown || text) ?? children ?? null,
    LoadingMessage: () => 'Loading...',
    SimpleInterfaceBlock: () => null,
    TwoOrThreeBox: () => null,
    ResponsiveNBox: () => null,
    NBox: () => null,
    HebrewText: () => null,
    EnglishText: () => null,
    LoadingRing: () => null,
    OnInView: ({ children }) => children,
    handleAnalyticsOnMarkdown: () => {},
  };
});
jest.mock('../NewsletterSignUpForm', () => ({ NewsletterSignUpForm: () => null }));
jest.mock('../NewsletterSignUpPage/NewsletterSignUpPageForm', () => ({ __esModule: true, default: () => null }));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { TeamMembersPage, JobsPage, ProductsPage } from '../StaticPages';

const jsonResponse = (body, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: String(status),
  json: () => Promise.resolve(body),
});

let container;
const render = async (Page) => {
  await act(async () => {
    ReactDOM.render(<Page />, container);
  });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
};

beforeEach(() => {
  container = document.createElement('div');
  global.fetch = jest.fn();
  jest.spyOn(console, 'error').mockImplementation(() => {});
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  delete global.SITE_CONTENT_SOURCE;
  delete global.STRAPI_INSTANCE;
  delete global.fetch;
  jest.restoreAllMocks();
});

const teamResponse = {
  data: {
    teamMembers: [
      {
        documentId: 'a',
        teamName: 'Ada Lovelace',
        teamTitle: 'Engineer',
        isTeamBoardMember: false,
        teamMemberImage: { url: 'https://img.example/ada.png' },
        localizations: [],
      },
      {
        documentId: 'b',
        teamName: 'Grace Hopper',
        teamTitle: null,
        isTeamBoardMember: true,
        teamMemberImage: null,
        localizations: [{ locale: 'he', teamName: 'גרייס הופר', teamTitle: null }],
      },
      {
        documentId: 'c',
        teamName: 'Chair Person',
        teamTitle: 'Chairman',
        isTeamBoardMember: true,
        teamMemberImage: null,
        localizations: [{ locale: 'he', teamName: 'יו"ר', teamTitle: 'יו"ר' }],
      },
    ],
  },
};

describe.each([
  ['sefaria', null],
  ['strapi', 'http://strapi.example:1337'],
])('SITE_CONTENT_SOURCE = %s', (source, strapiInstance) => {
  beforeEach(() => {
    global.SITE_CONTENT_SOURCE = source;
    global.STRAPI_INSTANCE = strapiInstance;
  });

  const expectRequest = (sefariaPath) => {
    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, options] = fetch.mock.calls[0];
    if (source === 'sefaria') {
      expect(url).toBe(sefariaPath);
      expect(options.method).toBeUndefined();
      expect(options.body).toBeUndefined();
    } else {
      expect(url).toBe('http://strapi.example:1337/graphql');
      expect(options.method).toBe('POST');
    }
  };

  it('team page renders members, including ones without Hebrew or a title', async () => {
    fetch.mockResolvedValue(jsonResponse(teamResponse));
    await render(TeamMembersPage);

    expectRequest('/api/site-content/team');
    const text = container.textContent;
    expect(text).toContain('Ada Lovelace');
    expect(text).toContain('Grace Hopper');
    expect(text).not.toContain('cannot be reached');
    const board = container.querySelector('.board-members').textContent;
    expect(board.indexOf('Chair Person')).toBeLessThan(board.indexOf('Grace Hopper')); // chairman first
  });

  it('jobs page groups postings and files a missing department under Other', async () => {
    fetch.mockResolvedValue(
      jsonResponse({
        data: {
          jobPostings: [
            {
              documentId: '1',
              jobLink: 'https://j/1',
              jobDescription: 'Backend',
              jobDepartmentCategory: 'Engineering',
            },
            { documentId: '2', jobLink: 'https://j/2', jobDescription: 'Mystery', jobDepartmentCategory: null },
          ],
        },
      })
    );
    await render(JobsPage);

    expectRequest('/api/site-content/jobs');
    const headings = [...container.querySelectorAll('.department h2')].map((h) => h.textContent);
    expect(headings).toEqual(['Engineering', 'Other']);
    expect(container.querySelector('.joblink').getAttribute('href')).toBe('https://j/1');
  });

  it('products page renders products in the order given', async () => {
    const product = (id, title) => ({
      documentId: id,
      title,
      rank: Number(id),
      url: null,
      type: null,
      description: 'Desc',
      rectanglion: { url: `https://img.example/${id}.png` },
      call_to_actions: [],
      localizations: [],
    });
    fetch.mockResolvedValue(jsonResponse({ data: { published: [product('1', 'First'), product('2', 'Second')] } }));
    await render(ProductsPage);

    expectRequest('/api/site-content/products');
    const titles = [...container.querySelectorAll('.productsTitle')].map((t) => t.textContent);
    expect(titles).toEqual(['First', 'Second']);
  });

  it('a failed request shows the CMS error on the team page', async () => {
    fetch.mockResolvedValue(jsonResponse({ error: 'unavailable' }, 503));
    await render(TeamMembersPage);
    expect(container.textContent).toContain("Sefaria's CMS cannot be reached");
  });
});

it('without STRAPI_INSTANCE the Strapi source shows the CMS error and makes no request', async () => {
  global.SITE_CONTENT_SOURCE = 'strapi';
  global.STRAPI_INSTANCE = null;
  await render(JobsPage);
  expect(fetch).not.toHaveBeenCalled();
  expect(container.textContent).toContain("Sefaria's CMS cannot be reached");
});
