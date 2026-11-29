// Turns the team, jobs and products responses into what the static pages render. Strapi's GraphQL
// endpoint and /api/site-content/{team,jobs,products} answer with the same shapes:
//   team:     {data: {teamMembers: [{documentId, teamName, teamTitle, isTeamBoardMember,
//              teamMemberImage: {url} | null, localizations: [{locale, teamName, teamTitle}]}]}}
//   jobs:     {data: {jobPostings: [{documentId, jobLink, jobDescription, jobDepartmentCategory}]}}
//   products: {data: {published: [{documentId, title, rank, url, type, description,
//              rectanglion: {url, alternativeText} | null, locale, call_to_actions: [{documentId, text, url,
//              icon: {url, alternativeText} | null, locale, localizations: [{documentId, locale, text}]}],
//              localizations: [{locale, title, type, description}]}]}}
// Top-level localized fields are the English values; Hebrew comes from `localizations`.

const HEBREW = 'he';
const OTHER_DEPARTMENT = 'Other';

// The Hebrew entry of a `localizations` list. Entries without a `locale` (Strapi's CTA query omits it) count
// as Hebrew, the only other locale.
const hebrewLocalization = (localizations) => {
  const list = Array.isArray(localizations) ? localizations.filter(Boolean) : [];
  return list.find((l) => l.locale === HEBREW) ?? list.find((l) => l.locale === undefined) ?? null;
};

// A response without the expected list is a failed request, so the page shows its error, not an empty list.
const listFrom = (response, key) => {
  const list = response?.data?.[key];
  if (!Array.isArray(list)) {
    throw new Error(`Response carried no ${key}`);
  }
  return list.filter(Boolean);
};

const normalizeTeamMembers = (response) =>
  listFrom(response, 'teamMembers').map((teamMember) => {
    const he = hebrewLocalization(teamMember.localizations);
    return {
      id: teamMember.documentId,
      isTeamBoardMember: Boolean(teamMember.isTeamBoardMember),
      teamMemberImage: teamMember.teamMemberImage?.url,
      teamMemberDetails: {
        teamName: { en: teamMember.teamName ?? null, he: he?.teamName ?? null },
        teamTitle: { en: teamMember.teamTitle ?? null, he: he?.teamTitle ?? null },
      },
    };
  });

// A team member's name in the given locale, falling back to the other one, for sorting and alt text.
const teamMemberName = (teamMember, locale = 'en') => {
  const { teamName } = teamMember.teamMemberDetails;
  return teamName[locale] || teamName.en || teamName.he || '';
};

const teamMemberEnglishTitle = (teamMember) => (teamMember.teamMemberDetails.teamTitle.en || '').toLowerCase();

const normalizeJobPostings = (response) =>
  listFrom(response, 'jobPostings').map((jobPosting) => ({
    id: jobPosting.documentId,
    jobLink: jobPosting.jobLink,
    jobDescription: jobPosting.jobDescription,
    jobDepartmentCategory:
      typeof jobPosting.jobDepartmentCategory === 'string' && jobPosting.jobDepartmentCategory
        ? jobPosting.jobDepartmentCategory.split('_').join(' ')
        : OTHER_DEPARTMENT,
  }));

// Job postings grouped by department, departments in order of first appearance.
const groupJobPostingsByDepartment = (jobPostings) =>
  jobPostings.reduce((grouped, jobPosting) => {
    const category = jobPosting.jobDepartmentCategory;
    if (!grouped[category]) {
      grouped[category] = [];
    }
    grouped[category].push(jobPosting);
    return grouped;
  }, {});

const normalizeProduct = (p) => {
  const he = hebrewLocalization(p.localizations);
  const ctaLabels = (p.call_to_actions ?? []).filter(Boolean).map((cta) => ({
    text: {
      en: cta.text,
      he: hebrewLocalization(cta.localizations)?.text,
    },
    url: cta.url,
    icon: { url: cta.icon?.url },
    id: cta.documentId,
  }));
  return {
    id: p.documentId,
    titles: { en: p.title, he: he?.title },
    rank: p.rank,
    type: { en: p.type, he: he?.type },
    url: p.url,
    desc: { en: p.description, he: he?.description },
    rectanglion: { url: p.rectanglion?.url },
    ctaLabels,
  };
};

const normalizeProducts = (products) => (products ?? []).filter(Boolean).map(normalizeProduct);

export {
  hebrewLocalization,
  normalizeTeamMembers,
  teamMemberName,
  teamMemberEnglishTitle,
  normalizeJobPostings,
  groupJobPostingsByDepartment,
  normalizeProducts,
  OTHER_DEPARTMENT,
};
