import type { QueryClient } from "@tanstack/react-query";
import { notFound } from "@tanstack/react-router";
import { viewerQuery } from "~/features/auth/viewer";
import type { AzLang } from "~/lib/topics/topic-model";
import { TOPIC_PAGE_SIZE, WORKS_TAB, activeTab, bucketTabs, visibleTabs, type TopicPageModel } from "~/lib/topics/topic-page";
import { nextReadQueryOptions, portalQueryOptions, sourceTextsQueryOptions, topicPageQueryOptions } from "~/lib/topics/topic-page-source";

// Apart from the page's component, so that the route (part of every page's first load) does not bring the page with it.

/** The tabs as the reader sees them (the Admin tab for moderators). */
export function tabsFor(page: TopicPageModel, lang: AzLang, moderator: boolean) {
  const tabs = bucketTabs(page.refs, lang, moderator);
  return { tabs, entries: visibleTabs(tabs, page.works) };
}

/**
 * What the server puts in the page: the topic (404 for one that does not exist or is not the Library's; Django's own page when its
 * pool cannot be confirmed), the first 70 texts of the tab shown, the portion's next reading and a portal's modules.
 */
export async function loadTopicPage(queryClient: QueryClient, slug: string, lang: AzLang, tab: string | undefined, transLangPref: string | undefined) {
  const [result, viewer] = await Promise.all([queryClient.ensureQueryData(topicPageQueryOptions(slug, lang)), queryClient.ensureQueryData(viewerQuery).catch(() => null)]);
  if (result.kind !== "page") throw notFound();
  const page = result.page;
  const { tabs, entries } = tabsFor(page, lang, !!viewer?.isStaff);
  const current = activeTab(entries, tab);
  const quiet = (p: Promise<unknown>) => p.catch(() => undefined);
  const first = current && current !== WORKS_TAB ? tabs[current]?.refs.slice(0, TOPIC_PAGE_SIZE).map((r) => r.ref) : undefined;
  await Promise.all([
    first?.length ? quiet(queryClient.ensureQueryData(sourceTextsQueryOptions(first, transLangPref))) : undefined,
    page.parasha ? quiet(queryClient.ensureQueryData(nextReadQueryOptions(page.parasha))) : undefined,
    page.portalSlug ? quiet(queryClient.ensureQueryData(portalQueryOptions(page.portalSlug))) : undefined,
  ]);
  return page;
}
