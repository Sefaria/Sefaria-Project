/**
 * The ExperimentHost for the active experiment's slots on this page (src/lib/experiments/host.ts), built from the reader's pieces the
 * way the surface host is (src/features/surfaces/SurfaceMount.tsx): the router, the reader state API, the workspace commands, the
 * viewer from the query cache, the interface language. Library text is read through the reader's query cache (textQueryOptions), so a
 * section the reader already has costs no request.
 *
 * @feature SHL-103 Reader experiments: modules, slots and the host
 * @feature SHL-107 Reader experiments: saving (the data store)
 */
import { useEffect, useMemo, useRef } from "react";
import { useRouter } from "@tanstack/react-router";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { PUBLIC_CONFIG, SITE_ORIGIN } from "~/lib/config";
import { withNext } from "~/lib/auth/utils";
import { browserHost, leavesClient } from "~/lib/routing/django-paths";
import { reportError } from "~/lib/monitoring/error-reporter";
import { gtagEvent } from "~/lib/analytics";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { createWorkspaceCommands, urlDefaultsFor, type WorkspaceRouter } from "~/lib/workspace/commands";
import type { Viewer } from "~/lib/auth/session";
import { textQueryOptions } from "~/lib/text/queries";
import { createExperimentHost } from "~/lib/experiments/host";
import { createDataStore } from "~/lib/experiments/data";
import type { ExperimentHost } from "~/lib/experiments/types";
import type { SurfaceRouter, UiState } from "~/lib/surfaces/host";
import { viewerQuery } from "~/features/auth/viewer";
import { useReaderSettings } from "~/features/reader/settings-context";
import { useReaderState } from "~/features/reader-state/context";
import { navigateInApp } from "~/lib/routing/in-app";

const viewerOf = (qc: QueryClient) => qc.getQueryData<Viewer | null>(viewerQuery.queryKey) ?? null;
const themeOf = (): UiState["theme"] => {
  const t = typeof document !== "undefined" ? document.documentElement.dataset.theme : undefined;
  return t === "dark" || t === "sepia" ? t : "light";
};

export interface ExperimentControls {
  exit: () => void;
  openFeedback: () => void;
  data?: ExperimentHost["data"];
}

/** The host for `slug` (null outside the reader state provider), stable across renders; its ui follows the interface language. */
export function useExperimentHost(slug: string, controls: ExperimentControls): ExperimentHost | null {
  const router = useRouter();
  const qc = useQueryClient();
  const readerState = useReaderState();
  const { settings } = useReaderSettings();
  const interfaceLang = useInterfaceLang();
  const defaults = useRef(urlDefaultsFor(settings));
  defaults.current = urlDefaultsFor(settings);
  const ctl = useRef(controls);
  ctl.current = controls;
  const ui = useMemo(() => {
    let value: UiState = { interfaceLang, theme: themeOf() };
    const subs = new Set<() => void>();
    return {
      get: () => value,
      set(next: UiState) {
        if (next.interfaceLang === value.interfaceLang && next.theme === value.theme) return;
        value = next;
        for (const cb of [...subs]) cb();
      },
      subscribe(cb: () => void) {
        subs.add(cb);
        return () => void subs.delete(cb);
      },
    };
    // the store is made once; the effect below keeps it current
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => ui.set({ interfaceLang, theme: themeOf() }), [ui, interfaceLang]);

  return useMemo(() => {
    if (!readerState) return null;
    const commands = createWorkspaceCommands(router as unknown as WorkspaceRouter, () => defaults.current);
    return createExperimentHost({
      slug,
      router: router as unknown as SurfaceRouter,
      state: readerState.api,
      commands,
      viewer: {
        get: () => {
          const v = viewerOf(qc);
          return v ? { id: v.id, name: v.name, ...(v.imageUrl ? { imageUrl: v.imageUrl } : {}) } : null;
        },
        subscribe(cb) {
          let last = JSON.stringify(viewerOf(qc));
          return qc.getQueryCache().subscribe(() => {
            const now = JSON.stringify(viewerOf(qc));
            if (now === last) return;
            last = now;
            cb();
          });
        },
      },
      requestSignIn: () => {
        const l = router.history.location;
        navigateInApp(router, { href: withNext("/login", `${l.pathname}${l.search}${l.hash}`) });
      },
      ui,
      leavesClient: (pathname) => leavesClient(pathname, browserHost(), PUBLIC_CONFIG.voicesOrigin),
      siteOrigin: SITE_ORIGIN,
      load: (href, replace) => (replace ? window.location.replace(href) : window.location.assign(href)),
      reportError: (error, where) => void reportError("boundary", error, { boundary: where }),
      event: (name, params) => gtagEvent(name, params),
      exit: () => ctl.current.exit(),
      openFeedback: () => ctl.current.openFeedback(),
      library: {
        async text(ref) {
          const p = await qc.fetchQuery(textQueryOptions(String(ref)));
          return { ref: p.ref, sectionRef: p.sectionRef, segments: p.segments.map((s) => ({ ref: s.ref, primary: s.primary, translation: s.translation })) };
        },
      },
      // the server decides (signed in, enrolled, an experiment that stores data); a refusal rejects with its code
      data: controls.data ?? createDataStore(slug),
    });
    // one host per experiment and page; the controls are read through the ref
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, readerState, router, qc, ui]);
}
