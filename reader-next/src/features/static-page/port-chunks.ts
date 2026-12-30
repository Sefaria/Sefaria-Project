/**
 * The ports too big for the static pages' own chunk (a form with its own API and strings), each a chunk of its own. The route's loader
 * awaits `loadPortChunk` before the page renders, so a move inside the app never shows an empty page; the browser loads the chunk again
 * while it hydrates the server's page, which stays on the screen meanwhile. Its stylesheet is in the server's head
 * (vite-plugins/page-kind-css.ts).
 */
const CHUNKS = {
  newsletter: () => import("./ports/newsletter/NewsletterPage"),
};

export const loadNewsletterPage = CHUNKS.newsletter;

export const isPortChunk = (page: string): page is keyof typeof CHUNKS => Object.hasOwn(CHUNKS, page);

export async function loadPortChunk(page: string): Promise<void> {
  if (isPortChunk(page)) await CHUNKS[page]();
}
