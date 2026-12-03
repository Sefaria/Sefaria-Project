/**
 * The active experiment's slug in the query cache (ACTIVE_EXPERIMENT_KEY), the way lab opt-ins are kept (LAB_OPTINS_KEY): the root
 * stores it from the `reader_exp` cookie on every navigation, on the server from the request and in the browser from document.cookie,
 * and the experiments shell stores a new one when an experiment is started. Small and outside the lazy chunk.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { useSyncExternalStore } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ACTIVE_EXPERIMENT_KEY } from "~/lib/experiments/catalogue";

export function storeActiveSlug(qc: QueryClient, slug: string | null): void {
  if ((qc.getQueryData<string | null>(ACTIVE_EXPERIMENT_KEY) ?? null) === slug) return;
  qc.setQueryData(ACTIVE_EXPERIMENT_KEY, slug);
}

export function activeSlugOf(qc: QueryClient): string | null {
  return qc.getQueryData<string | null>(ACTIVE_EXPERIMENT_KEY) ?? null;
}

export function useActiveSlug(): string | null {
  const qc = useQueryClient();
  return useSyncExternalStore(
    (cb) => qc.getQueryCache().subscribe(cb),
    () => activeSlugOf(qc),
    () => activeSlugOf(qc),
  );
}
