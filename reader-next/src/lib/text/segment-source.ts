/**
 * Which stored text an element on the page shows. SegmentText notes it for each element it renders, so code outside React can map what
 * is on screen (vowels hidden, a note open, a search word wrapped) back to the version's own text. Kept by element, weakly: nothing
 * is read until someone asks, and nothing outlives the element.
 */
export interface SegmentSource {
  /** One segment of one version, as the API gave it. */
  html: string;
  /** The version's language code (actualLanguage). */
  lang: string;
}

const sources = new WeakMap<Element, SegmentSource>();

export const noteSegmentSource = (el: Element, source: SegmentSource): void => void sources.set(el, source);
export const segmentSourceOf = (el: Element): SegmentSource | undefined => sources.get(el);
