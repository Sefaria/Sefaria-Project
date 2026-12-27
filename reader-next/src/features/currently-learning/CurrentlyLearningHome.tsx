import { HomeSection } from "~/ui/CurrentlyLearning/HomeSection";
import { useCurrentlyLearning } from "./use-currently-learning";

/**
 * The library home's Currently Learning section, which took the place of Recently Viewed. `phone`: the band of compact rows
 * (both are rendered with the page; CSS shows one or the other). Nothing with reading history off, or with no texts yet.
 *
 * @feature USL-014 Currently learning: recent books
 */
export function CurrentlyLearningHome({ phone }: { phone?: boolean }) {
  const { books, signedIn, historyOn, lookup, next } = useCurrentlyLearning();
  if (!historyOn || !books) return null;
  return <HomeSection books={books} signedIn={signedIn} phone={phone} next={next} lookup={lookup} />;
}
