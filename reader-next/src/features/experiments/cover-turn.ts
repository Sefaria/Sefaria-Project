/**
 * Something that appears over the page by itself waits its turn (features/shell/page-cover.ts): it is shown only once nothing else
 * covers the page, and while it is shown it says so, so nothing else opens by itself over it (My Siddur's sheet). Once up it stays up
 * until it is no longer wanted.
 *
 * @feature SHL-102 Reader experiments: active experiment and try-link (the sheet never covers, or is covered by, My Siddur's)
 */
import { useEffect, useState } from "react";
import { usePageCover } from "~/features/shell/page-cover";

export function useCoverTurn(name: string, wanted: boolean): boolean {
  const [up, setUp] = useState(false);
  const coveredByOther = usePageCover(name, up);
  const show = wanted && (up || coveredByOther === false);
  useEffect(() => setUp(show), [show]);
  return show;
}
