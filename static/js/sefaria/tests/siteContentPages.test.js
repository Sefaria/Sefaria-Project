import {
  hebrewLocalization,
  normalizeTeamMembers,
  teamMemberName,
  teamMemberEnglishTitle,
  normalizeJobPostings,
  groupJobPostingsByDepartment,
  normalizeProducts,
  OTHER_DEPARTMENT,
} from '../siteContentPages';

describe('hebrewLocalization', () => {
  it('picks the "he" entry, wherever it is', () => {
    expect(
      hebrewLocalization([
        { locale: 'fr', title: 'x' },
        { locale: 'he', title: 'כ' },
      ])
    ).toEqual({
      locale: 'he',
      title: 'כ',
    });
  });
  it('treats an entry without a locale as Hebrew (Strapi CTA localizations)', () => {
    expect(hebrewLocalization([{ text: 'לחצו' }])).toEqual({ text: 'לחצו' });
  });
  it.each([[[]], [null], [undefined], [[null]], [[{ locale: 'en', title: 'x' }]]])('returns null for %p', (list) => {
    expect(hebrewLocalization(list)).toBeNull();
  });
});

describe('normalizeTeamMembers', () => {
  const member = (overrides = {}) => ({
    documentId: 'tm1',
    teamName: 'Ada Lovelace',
    teamTitle: 'Engineer',
    isTeamBoardMember: false,
    teamMemberImage: { url: 'https://storage.googleapis.com/b/site-content/ada.png' },
    localizations: [{ locale: 'he', teamName: 'עדה לאבלייס', teamTitle: 'מהנדסת' }],
    ...overrides,
  });

  it('maps the GraphQL/site-content shape', () => {
    expect(normalizeTeamMembers({ data: { teamMembers: [member()] } })).toEqual([
      {
        id: 'tm1',
        isTeamBoardMember: false,
        teamMemberImage: 'https://storage.googleapis.com/b/site-content/ada.png',
        teamMemberDetails: {
          teamName: { en: 'Ada Lovelace', he: 'עדה לאבלייס' },
          teamTitle: { en: 'Engineer', he: 'מהנדסת' },
        },
      },
    ]);
  });

  it('does not throw for a member without a Hebrew localization or image', () => {
    const [m] = normalizeTeamMembers({
      data: { teamMembers: [member({ localizations: [], teamMemberImage: null, teamTitle: null })] },
    });
    expect(m.teamMemberDetails.teamName).toEqual({ en: 'Ada Lovelace', he: null });
    expect(m.teamMemberImage).toBeUndefined();
    expect(teamMemberName(m, 'he')).toBe('Ada Lovelace');
    expect(teamMemberEnglishTitle(m)).toBe('');
  });

  it('falls back to the Hebrew name when there is no English one', () => {
    const [m] = normalizeTeamMembers({ data: { teamMembers: [member({ teamName: null })] } });
    expect(teamMemberName(m, 'en')).toBe('עדה לאבלייס');
  });

  it.each([[{}], [{ data: null }], [{ data: {} }], [null]])('throws for a response without teamMembers: %p', (r) => {
    expect(() => normalizeTeamMembers(r)).toThrow('teamMembers');
  });
});

describe('normalizeJobPostings / groupJobPostingsByDepartment', () => {
  const job = (id, department) => ({
    documentId: id,
    jobLink: `https://jobs.example/${id}`,
    jobDescription: `Job ${id}`,
    jobDepartmentCategory: department,
  });

  it('turns underscores into spaces and groups in order of first appearance', () => {
    const grouped = groupJobPostingsByDepartment(
      normalizeJobPostings({
        data: { jobPostings: [job('1', 'Engineering'), job('2', 'HR_and_Operations'), job('3', 'Engineering')] },
      })
    );
    expect(Object.keys(grouped)).toEqual(['Engineering', 'HR and Operations']);
    expect(grouped.Engineering.map((j) => j.id)).toEqual(['1', '3']);
  });

  it('accepts department labels that already use spaces', () => {
    const [j] = normalizeJobPostings({ data: { jobPostings: [job('1', 'Marketing and Communications')] } });
    expect(j.jobDepartmentCategory).toBe('Marketing and Communications');
  });

  it.each([[null], [undefined], ['']])('files a posting with department %p under "Other" instead of throwing', (d) => {
    const [j] = normalizeJobPostings({ data: { jobPostings: [job('1', d)] } });
    expect(j.jobDepartmentCategory).toBe(OTHER_DEPARTMENT);
  });

  it('an empty list means no open positions', () => {
    expect(groupJobPostingsByDepartment(normalizeJobPostings({ data: { jobPostings: [] } }))).toEqual({});
  });

  it('throws for a response without jobPostings', () => {
    expect(() => normalizeJobPostings({ data: null })).toThrow('jobPostings');
  });
});

describe('normalizeProducts', () => {
  const product = (overrides = {}) => ({
    documentId: 'p1',
    title: 'Sefaria App',
    rank: 1,
    url: 'https://www.sefaria.org/mobile',
    type: 'App',
    description: 'Read **anywhere**',
    rectanglion: { url: 'https://storage.googleapis.com/b/site-content/app.png', alternativeText: '' },
    locale: 'en',
    call_to_actions: [
      {
        documentId: 'c1',
        text: 'Download',
        url: 'https://apps.example',
        icon: { url: 'https://storage.googleapis.com/b/site-content/dl.svg', alternativeText: '' },
        locale: 'en',
        localizations: [{ documentId: 'c1', locale: 'he', text: 'הורדה' }],
      },
    ],
    localizations: [{ locale: 'he', title: 'אפליקציית ספריא', type: 'אפליקציה', description: 'קראו בכל מקום' }],
    ...overrides,
  });

  it('maps the GraphQL/site-content shape', () => {
    expect(normalizeProducts([product()])).toEqual([
      {
        id: 'p1',
        titles: { en: 'Sefaria App', he: 'אפליקציית ספריא' },
        rank: 1,
        type: { en: 'App', he: 'אפליקציה' },
        url: 'https://www.sefaria.org/mobile',
        desc: { en: 'Read **anywhere**', he: 'קראו בכל מקום' },
        rectanglion: { url: 'https://storage.googleapis.com/b/site-content/app.png' },
        ctaLabels: [
          {
            id: 'c1',
            text: { en: 'Download', he: 'הורדה' },
            url: 'https://apps.example',
            icon: { url: 'https://storage.googleapis.com/b/site-content/dl.svg' },
          },
        ],
      },
    ]);
  });

  it('survives missing Hebrew, CTAs, icons and images', () => {
    const [p] = normalizeProducts([product({ localizations: [], call_to_actions: null, rectanglion: null }), null]);
    expect(p.titles).toEqual({ en: 'Sefaria App', he: undefined });
    expect(p.ctaLabels).toEqual([]);
    expect(p.rectanglion).toEqual({ url: undefined });
  });

  it('returns an empty list for a missing list', () => {
    expect(normalizeProducts(undefined)).toEqual([]);
  });
});
