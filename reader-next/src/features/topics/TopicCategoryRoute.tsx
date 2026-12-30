import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { langCode, useInterfaceLang } from "~/lib/i18n/interface-lang";
import { shouldDisplayInModule, sortTopicsCompare, topicCard } from "~/lib/topics/topic-model";
import { topicTocPageQueryOptions } from "~/lib/topics/toc-source";
import { trendingTopicsQueryOptions } from "~/lib/topics/topics-api";
import { LoadingState } from "~/ui/Feedback/Feedback";
import { PromoSlot, SidebarFooter } from "~/ui/NavSidebar/NavSidebar";
import { AboutTopics, SponsorADay, StudyCompanion, TrendingTopics } from "~/ui/NavSidebar/TopicModules";
import { TopicCard, TopicCardGrid } from "~/ui/TopicsNav/TopicCard";
import { TopicCategoryPage } from "~/ui/TopicsNav/TopicsPages";
import { topicPageHref } from "~/ui/NavSidebar/TopicModules";

/**
 * `/topics/category/<slug>`: a topic category's subtopics as cards (the old TopicCategory).
 *
 * @feature TOP-013 Topic category page
 * @feature TOP-012 Topic card
 */
export function TopicCategoryRoute({ slug }: { slug: string }) {
  const lang = langCode(useInterfaceLang());
  const page = useQuery(topicTocPageQueryOptions(slug)).data;
  const trending = useQuery(trendingTopicsQueryOptions(lang)).data;
  const cards = useMemo(() => {
    if (!page) return [];
    const topLevel = new Set(page.topLevel);
    return page.entries
      .filter((e) => shouldDisplayInModule(e))
      .sort(sortTopicsCompare(lang, topLevel))
      .map((e) => topicCard(e))
      .filter((c) => c !== null);
  }, [page, lang]);
  if (!page?.title) return <LoadingState />;
  return (
    <TopicCategoryPage
      title={page.title}
      panelCategory={page.path.join("|") || "Topic Landing"}
      cards={
        <TopicCardGrid>
          {cards.map((c) => (
            <TopicCard key={c.slug} href={c.isCategory ? c.href : topicPageHref(c.slug)} routed title={c.title} description={c.description} analyticsEvent="navto_topic:click" />
          ))}
        </TopicCardGrid>
      }
      sidebar={
        <>
          <AboutTopics />
          {slug === "torah-portions" && lang === "en" ? <StudyCompanion /> : null}
          <PromoSlot />
          <TrendingTopics topics={trending} />
          <SponsorADay />
        </>
      }
      footer={<SidebarFooter />}
    />
  );
}
