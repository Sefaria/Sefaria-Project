/**
 * useLab: is a lab (src/lib/labs.ts) on for this page? Reads the remote config the root loader already put in the query cache (on the
 * server, and dehydrated into the page, so the server and the hydrating client agree) and the deployment's PUBLIC_LABS. Never fetches
 * itself; without a query client (an isolated test) only PUBLIC_LABS counts. The labs this browser opted in to (a /social link opts it in
 * to `social`) are in the cache too, under LAB_OPTINS_KEY: the root route reads them from the cookies, on the server and in the browser.
 * A signed-in reader (the viewer query, also loaded by the root) has SIGNED_IN_LABS on as well (src/lib/labs.ts).
 */
import { useCallback, useContext, useSyncExternalStore } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { PUBLIC_CONFIG } from "~/lib/config";
import { LAB_OPTINS_KEY, effectiveOptIns, labEnabled, type LabName } from "~/lib/labs";
import { viewerQuery } from "~/features/auth/viewer";

const REMOTE_CONFIG_KEY = ["remote-config"] as const;
const noSubscribe = () => () => {};

export function useLab(name: LabName): boolean {
  const qc = useContext(QueryClientContext);
  const subscribe = useCallback((cb: () => void) => (qc ? qc.getQueryCache().subscribe(cb) : () => {}), [qc]);
  const read = () => qc?.getQueryData<Record<string, unknown>>(REMOTE_CONFIG_KEY);
  const remote = useSyncExternalStore(qc ? subscribe : noSubscribe, read, read);
  const readOptIns = () => qc?.getQueryData<readonly LabName[]>(LAB_OPTINS_KEY);
  const optedIn = useSyncExternalStore(qc ? subscribe : noSubscribe, readOptIns, readOptIns);
  const readSignedIn = () => !!qc?.getQueryData(viewerQuery.queryKey);
  const signedIn = useSyncExternalStore(qc ? subscribe : noSubscribe, readSignedIn, readSignedIn);
  return labEnabled(name, remote, PUBLIC_CONFIG.labs, effectiveOptIns(optedIn, signedIn));
}
