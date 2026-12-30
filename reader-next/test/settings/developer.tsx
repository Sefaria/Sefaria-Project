/**
 * Shared setup for the Developer tab's tests: the in-memory API as fetch, a page to render on, and the interactions.
 * The API is a fetch stand-in rather than msw because most of these tests run on fake timers, which msw's own timers would hang on.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserHistory, createRootRoute, createRouter, RouterContextProvider } from "@tanstack/react-router";
import { act, cleanup as unmountAll, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { vi } from "vitest";
import { InterfaceLangProvider, type InterfaceLang } from "~/lib/i18n/interface-lang";
import { resetArrivalForTests } from "~/lib/settings/developer/analytics";
import { resetEmailLinkForTests, type EmailLink } from "~/lib/settings/developer/email-link";
import { bi, type StringKey, type StringParams } from "~/lib/settings/strings";
import { DeveloperSettings, type DeveloperTabProps } from "~/features/settings/developer/DeveloperSettings";
import { resetShownForTests } from "~/features/settings/developer/use-developer-state";
import { createFakeApi, listed, type Stored } from "~/features/settings/developer/fake-api";
import styles from "~/features/settings/developer/developer.module.css";

export * from "~/features/settings/developer/fake-api";
export { act, fireEvent, screen, within };

/** The in-memory API as this test's fetch. */
export function fakeServer(initial: Stored = {}, link: EmailLink | null = null) {
  const api = createFakeApi(initial, link);
  const fetchMock = vi.fn(api.fetch);
  vi.stubGlobal("fetch", fetchMock);
  return { ...api, fetchMock };
}
export type FakeServer = ReturnType<typeof fakeServer>;

/* ---- the page ---- */

type TestRouter = ReturnType<typeof newRouter>;
const newRouter = () => createRouter({ routeTree: createRootRoute(), history: createBrowserHistory() });
let router: TestRouter;
let lang: InterfaceLang = "english";
export const setLang = (next: InterfaceLang) => void (lang = next);
export const currentRouter = () => router;

/** A page load at the tab's address, as a new visit: `historyState` is the entry's own, as after a reload. */
export function loadSettings({ search = "", historyState = null, path = "/settings/developer" }: { search?: string; historyState?: unknown; path?: string } = {}) {
  router?.history.destroy();
  window.history.replaceState(historyState, "", path + search);
  document.cookie = "csrftoken=test-csrf-token";
  resetShownForTests();
  resetArrivalForTests();
  resetEmailLinkForTests();
  lang = "english";
  router = newRouter();
}

export function renderElement(element: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false, retry: false } } });
  // positioned text is block-level to a browser, which puts a space around it in names; jsdom has no stylesheet to know that from
  const page = (child: ReactNode) => (
    <QueryClientProvider client={client}>
      <style>{`.${styles.srOnly} { display: block; }`}</style>
      <RouterContextProvider router={router as never}>
        <InterfaceLangProvider lang={lang}>{child}</InterfaceLangProvider>
      </RouterContextProvider>
    </QueryClientProvider>
  );
  const view = render(page(element));
  return { container: view.container, rerender: (next: ReactNode) => view.rerender(page(next)) };
}

export function renderSettings(developer: Stored | null, extra: Partial<DeveloperTabProps> = {}) {
  let props: DeveloperTabProps = {
    initial: developer && listed(developer), projectId: null, account: { email: "user1@example.com", fullName: "Reader One" },
    onProjectChange: vi.fn(), onSessionEnded: vi.fn(), homeSignal: 0, socialProviders: [], ...extra,
  };
  const view = renderElement(<DeveloperSettings {...props} />);
  return {
    ...view,
    props,
    update(next: Partial<DeveloperTabProps>) {
      props = { ...props, ...next };
      view.rerender(<DeveloperSettings {...props} />);
    },
  };
}
export const cleanup = unmountAll;

/* ---- interactions ---- */

const flush = async () => {
  for (let i = 0; i < 40; i++) await Promise.resolve();
};
/** Lets the fake API's answers settle: renders only happen between acts, and an answer can lead to another request. */
export const settle = async () => {
  for (let i = 0; i < 4; i++) await act(flush);
};
export const click = async (element: Element) => {
  fireEvent.click(element);
  await settle();
};
export const type = (element: Element, value: string) => void fireEvent.change(element, { target: { value } });
export const blur = (element: Element) => void fireEvent.blur(element);
export const hover = (element: Element) => void fireEvent.mouseOver(element);
export const focus = (element: HTMLElement) => act(() => element.focus());
export const press = (target: Element, name: string, init = {}) => void fireEvent.keyDown(target, { key: name, ...init });
/** Moves fake timers on, letting the promises they start settle. */
export const advance = async (ms: number) => {
  // a second at a time: a countdown sets its next tick only once the last one has rendered
  for (let left = ms; left > 0; left -= 1000) {
    await act(async () => {
      vi.advanceTimersByTime(Math.min(left, 1000));
      await flush();
    });
  }
  await settle();
};
/** jsdom fires popstate on a later task. */
export const popped = async () => {
  await new Promise((r) => setTimeout(r, 20));
  await settle();
};

export const en = (id: StringKey, params?: StringParams) => bi(id, params).en;
type Name = string | RegExp;
export const button = (name: Name, root?: HTMLElement) => (root ? within(root) : screen).getByRole<HTMLButtonElement>("button", { name });
export const queryButton = (name: Name, root?: HTMLElement) => (root ? within(root) : screen).queryByRole<HTMLButtonElement>("button", { name });
export const heading = (name: Name) => screen.getByRole("heading", { name });
export const field = (label: Name) => screen.getByLabelText<HTMLInputElement>(label);
/** An element that must be there. */
export const $ = <T extends HTMLElement = HTMLElement>(selector: string, root: ParentNode = document) => {
  const found = root.querySelector<T>(selector);
  if (!found) throw new Error(`nothing matches ${selector}`);
  return found;
};
/** Picks an option in a Select, found by its label. */
export const choose = async (label: string, option: Name) => {
  await click(button(new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`)));
  await click(screen.getByRole("option", { name: option }));
};
/** A project's section on the home page, found by its name. */
export const findProject = (name: string) =>
  screen.queryAllByRole("region").find((r) => {
    const title = document.getElementById(r.getAttribute("aria-labelledby") ?? "");
    return !!title?.classList.contains(styles.projName!) && !!title.textContent?.startsWith(name);
  });
export const projectSection = (name: string) => {
  const section = findProject(name);
  if (!section) throw new Error(`no project called ${name}`);
  return section;
};
