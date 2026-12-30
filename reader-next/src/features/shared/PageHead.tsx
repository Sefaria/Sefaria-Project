import { Asset, HeadContent, useRouter, useTags } from "@tanstack/react-router";

/**
 * The routes' head tags, as the router's own HeadContent renders them, with the scripts' preloads marked low priority.
 *
 * The page arrives rendered, so its text needs the stylesheets and fonts, not the scripts. A `modulepreload` is fetched at high
 * priority by default, and the ~80 on a reader page shared a slow phone's connection with the stylesheets that hold up the first paint.
 * The scripts still start with the page; they wait only for what is painted first. The router has no setting for this.
 */
function LowPriorityScriptsHead() {
  const nonce = useRouter().options.ssr?.nonce;
  return useTags().map((tag) => {
    const { attrs } = tag as { attrs?: Record<string, unknown> };
    const shown = tag.tag === "link" && attrs?.rel === "modulepreload" ? ({ ...tag, attrs: { ...attrs, fetchPriority: "low" } } as typeof tag) : tag;
    return <Asset {...shown} key={`tsr-meta-${JSON.stringify(tag)}`} nonce={nonce} />;
  });
}

/** In dev the router's own component stays: it also takes out the styles Start adds for development. */
export const PageHead = import.meta.env.DEV ? HeadContent : LowPriorityScriptsHead;
