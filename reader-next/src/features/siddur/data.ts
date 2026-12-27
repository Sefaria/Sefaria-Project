/**
 * My Siddur's data: whether it is on (remote config `siddur_personalization`, and a phone-sized screen), the siddurim offered and
 * the reader's choice.
 *
 * The old client gets the last two in every page's props; this one asks /api/siddur/choice, only while the switch is on. On the
 * server the reader's own Cookie header is forwarded (the choice is the profile's, or the visit cookie's) and the answer is
 * dehydrated into the page, so the reader bar is drawn right the first time and hydration does not ask again.
 *
 * My Siddur is for phones. sefaria.org decides that from the User-Agent on the server; this client decides everything about layout
 * from the screen's width (one panel at 842px and under), so that is the rule here too, known once the page is in the browser.
 *
 * @feature SHL-099 Saving and switching siddur
 */
import { createServerFn } from "@tanstack/react-start";
import { getRequestHeader } from "@tanstack/react-start/server";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { POLICIES } from "~/lib/cache/policies";
import { API_ORIGIN } from "~/lib/config";
import { remoteConfigQueryOptions } from "~/lib/shell/remote-config";
import { bookById, bookEntry, type SiddurBook, type SiddurBooks, type SiddurData } from "~/lib/siddur/books";
import { fetchSiddurData, siddurFlagOn } from "~/lib/siddur/choice";
import { useMediaQuery } from "~/lib/ui/use-media-query";
import { useViewer } from "../auth/viewer";

const getSiddurDataOnServer = createServerFn({ method: "GET" }).handler(async (): Promise<SiddurData> => fetchSiddurData(API_ORIGIN, getRequestHeader("cookie") ?? ""));

export const siddurDataQuery = queryOptions({
  queryKey: ["user", "siddur"] as const,
  queryFn: (): Promise<SiddurData> => (typeof window === "undefined" ? getSiddurDataOnServer() : fetchSiddurData("")),
  staleTime: 5 * 60_000,
  gcTime: POLICIES.user.gcTime,
  retry: false,
});

/** One panel at a time: where the reader is a phone's (TextPanel's own rule). */
export const PHONE_QUERY = "(max-width: 842px)";

export interface MySiddurState {
  /** The switch is on (whatever the screen). */
  on: boolean;
  /** On, and on a phone-sized screen: false on the server and in the first render. */
  active: boolean;
  books: SiddurBooks | undefined;
  /** The siddur the reader chose (saved to the account, or kept for the visit), if it is still offered. */
  chosen: SiddurBook | undefined;
  /** The offered siddur with this index title, while the switch is on. */
  offered: (title: string | null | undefined) => SiddurBook | undefined;
  /** The choice as this page now knows it (after saving it or keeping it for the visit). */
  setChosenId: (siddurId: string) => void;
}

export function useMySiddur(): MySiddurState {
  const qc = useQueryClient();
  // The switches the root loader already fetched, read where they are: a panel never asks for them itself.
  const subscribe = useCallback((cb: () => void) => qc.getQueryCache().subscribe(cb), [qc]);
  const readFlag = () => siddurFlagOn(qc.getQueryData<Record<string, unknown>>(remoteConfigQueryOptions().queryKey));
  const on = useSyncExternalStore(subscribe, readFlag, readFlag);
  const data = useQuery({ ...siddurDataQuery, enabled: on }).data;
  const phone = useMediaQuery(PHONE_QUERY);
  const books = on ? data?.siddurBooks : undefined;
  const offered = useCallback((title: string | null | undefined) => bookEntry(books, title), [books]);
  const setChosenId = useCallback((siddurId: string) => qc.setQueryData<SiddurData>(siddurDataQuery.queryKey, (d) => (d ? { ...d, siddurId } : d)), [qc]);
  return { on, active: on && phone, books, chosen: bookById(books, data?.siddurId), offered, setChosenId };
}

/** The siddur saved to the signed-in reader's account, on a phone with My Siddur on; null for anyone else. */
export function useSavedSiddur(): SiddurBook | null {
  const viewer = useViewer();
  const { active, chosen } = useMySiddur();
  return active && viewer && chosen ? chosen : null;
}
