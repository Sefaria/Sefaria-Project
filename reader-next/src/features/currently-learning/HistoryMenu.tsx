import { useEffect } from "react";
import { useHistoryIconState, useHistoryListOpen } from "~/lib/user/history-icon-state";
import { HistoryDrawerButton, HistoryDropdown, HistoryListBody } from "~/ui/CurrentlyLearning/HistoryList";
import { useCurrentlyLearning } from "./use-currently-learning";

/** The list's content: mounted while the list is open, and loaded again on each opening. */
function ListContent({ inDrawer }: { inDrawer?: boolean }) {
  const { books, failed, reload, signedIn, historyOn, lookup, next } = useCurrentlyLearning();
  useEffect(() => reload(), [reload]);
  return <HistoryListBody books={books} failed={failed} onRetry={reload} signedIn={signedIn} historyOn={historyOn} next={next} lookup={lookup} inDrawer={inDrawer} />;
}

/**
 * Desktop: the site header's history icon, whose drop-down lists the reader's last texts.
 *
 * @feature USL-014 Currently learning: recent books
 */
export function HeaderHistoryMenu() {
  const [open, setOpen] = useHistoryListOpen();
  const { prompt } = useHistoryIconState();
  return (
    <HistoryDropdown open={open} onOpenChange={setOpen} active={prompt}>
      <ListContent />
    </HistoryDropdown>
  );
}

/**
 * Phones: the history icon at the end of the site header (`phone`) or in the reader's bar (`bar`), whose drawer lists the
 * reader's last texts.
 *
 * @feature USL-014 Currently learning: recent books
 */
export function HistoryDrawerMenu({ place }: { place: "phone" | "bar" }) {
  const [open, setOpen] = useHistoryListOpen();
  const { prompt } = useHistoryIconState();
  return (
    <HistoryDrawerButton open={open} onOpenChange={setOpen} active={prompt} place={place}>
      <ListContent inDrawer />
    </HistoryDrawerButton>
  );
}
