import type { QueryClient } from "@tanstack/react-query";
import { notFound, redirect } from "@tanstack/react-router";
import { calendarsQueryOptions } from "~/lib/library/calendars";
import { keepSocialCtx } from "~/lib/reader/ctx";
import type { AzLang } from "~/lib/topics/topic-model";
import { azSliceQueryOptions, numLibraryTopicsQueryOptions, topicTocPageQueryOptions } from "~/lib/topics/toc-source";
import { featuredTopicQueryOptions, trendingTopicsQueryOptions, upcomingDayQueryOptions } from "~/lib/topics/topics-api";

// What the topics routes load before their pages render. Apart from the pages' components, so that the routes (part of every page's
// first load) do not bring the pages with them.

/** What the server puts in the landing page: everything but the random samples (the cloud and the cards, as the old page fetched them). */
export async function loadTopicsLanding(queryClient: QueryClient, lang: AzLang, diaspora: boolean) {
  const quiet = (p: Promise<unknown>) => p.catch(() => undefined);
  await Promise.all([
    quiet(queryClient.ensureQueryData(topicTocPageQueryOptions(""))),
    quiet(queryClient.ensureQueryData(numLibraryTopicsQueryOptions())),
    quiet(queryClient.ensureQueryData(trendingTopicsQueryOptions(lang))),
    quiet(queryClient.ensureQueryData(featuredTopicQueryOptions(lang))),
    quiet(queryClient.ensureQueryData(upcomingDayQueryOptions("parasha", lang))),
    quiet(queryClient.ensureQueryData(upcomingDayQueryOptions("holiday", lang))),
    quiet(queryClient.ensureQueryData(calendarsQueryOptions(diaspora))),
  ]);
}

export async function loadAllTopics(queryClient: QueryClient, letter: string, lang: AzLang) {
  await Promise.all([queryClient.ensureQueryData(azSliceQueryOptions(letter, lang)).catch(() => undefined), queryClient.ensureQueryData(trendingTopicsQueryOptions(lang)).catch(() => undefined)]);
}

/**
 * The category's TOC page and the trending list. A slug that is not a category goes on to its topic page, which decides whether
 * the topic exists (the old client crashed on `/topics/category/<a topic>`, a blank page; Django's own 404 is not this client's).
 */
export async function loadTopicCategory(queryClient: QueryClient, slug: string, lang: AzLang, search = "") {
  const [page] = await Promise.all([queryClient.ensureQueryData(topicTocPageQueryOptions(slug)), queryClient.ensureQueryData(trendingTopicsQueryOptions(lang)).catch(() => undefined)]);
  if (!page) throw redirect({ href: keepSocialCtx(`/topics/${encodeURIComponent(slug)}`, search), replace: true });
  if (!page.title) throw notFound();
  return { title: page.title };
}
