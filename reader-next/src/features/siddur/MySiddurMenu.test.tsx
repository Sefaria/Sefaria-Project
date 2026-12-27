import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { analyticsLog } from "~/lib/analytics";
import type { SiddurData } from "~/lib/siddur/books";
import { markMenuNotePending, menuNoteState } from "~/lib/siddur/choice";
import { SIDDUR_BOOKS } from "~/lib/siddur/fixture";
// an index answer that passes the API contract; only its first section matters here
import genesisDetails from "../../../fixtures/api/genesis-1/index-contracted.json";
import { server } from "../../../test/msw/server";
import { setMobileMenuOpen } from "../shell/mobile-menu";
import { siddurDataQuery } from "./data";
import { MySiddurMenuNoteHost, useMySiddurMenuLink, useMySiddurNoteShown, useMySiddurSavedAfterLogin } from "./MySiddurMenu";

let phone = true;
let qc: QueryClient;
interface Opts { flag?: boolean; siddurId?: string | null; signedIn?: boolean }
function client({ flag = true, siddurId = "sefard-standard", signedIn = true }: Opts = {}) {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(["remote-config"], flag ? { siddur_personalization: true } : {});
  qc.setQueryData<SiddurData>(siddurDataQuery.queryKey, { siddurId, siddurBooks: SIDDUR_BOOKS });
  qc.setQueryData(["user", "viewer"], signedIn ? { id: 7, name: "Reader One" } : null);
  return qc;
}
function Shell({ menuOpen = false }: { menuOpen?: boolean }) {
  const link = useMySiddurMenuLink(menuOpen);
  useMySiddurSavedAfterLogin();
  const noted = useMySiddurNoteShown();
  return (
    <div>
      <button type="button" aria-controls="mobile-nav" data-noted={noted || undefined}>Menu</button>
      <MySiddurMenuNoteHost />
      {link ? <a href={link.href} data-testid="link" onClick={(e) => (e.preventDefault(), link.onClick())}>My Siddur</a> : null}
    </div>
  );
}
const tree = (props: { menuOpen?: boolean } = {}) => <QueryClientProvider client={qc}><Shell {...props} /></QueryClientProvider>;
const show = (opts: Opts = {}, props: { menuOpen?: boolean } = {}) => (client(opts), render(tree(props)));
const events = (name: string) =>
  analyticsLog.filter((e) => e.channel === "gtag" && e.name === name).map((e) => {
    const { transport_type: _beacon, message_view_id: _id, ...fields } = e.params ?? {};
    return fields;
  });
const firstSection = (calls: string[] = []) =>
  server.use(
    http.get("*/api/v2/index/:title", ({ params }) => {
      calls.push(String(params.title));
      return HttpResponse.json({ ...genesisDetails, title: "Siddur Sefard", firstSectionRef: "Siddur Sefard, Upon Arising, Modeh Ani" });
    }),
  );

beforeEach(() => {
  phone = true;
  window.matchMedia = ((q: string) => ({ matches: phone, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
  document.cookie.split(";").forEach((c) => (document.cookie = `${c.split("=")[0]!.trim()}=; path=/; max-age=0`));
  window.localStorage.clear();
  analyticsLog.length = 0;
  setMobileMenuOpen(false);
});

// @feature SHL-101
describe("the phone menu's My Siddur link", () => {
  it("opens the siddur's table of contents until its first section is known, and looks that up only once the menu is open", async () => {
    const calls: string[] = [];
    firstSection(calls);
    const view = show();
    expect(screen.getByTestId("link")).toHaveAttribute("href", "/Siddur_Sefard");
    expect(calls).toEqual([]);
    view.rerender(tree({ menuOpen: true }));
    await waitFor(() => expect(screen.getByTestId("link")).toHaveAttribute("href", "/Siddur_Sefard,_Upon_Arising,_Modeh_Ani"));
    expect(calls).toHaveLength(1);
  });
  it("pins the saved siddur's version where it has one", async () => {
    server.use(http.get("*/api/v2/index/:title", () => HttpResponse.json({ ...genesisDetails, title: "Siddur Edot HaMizrach", firstSectionRef: "Siddur Edot HaMizrach, Preparatory Prayers, Modeh Ani" })));
    show({ siddurId: "edot-hamizrach" }, { menuOpen: true });
    await waitFor(() => expect(screen.getByTestId("link").getAttribute("href")).toContain("?ven=english|Sefaria_Community_Translation"));
  });
  it.each([
    ["the switch is off", { flag: false }],
    ["nobody is signed in (a choice kept for the visit is not a saved siddur)", { signedIn: false }],
    ["no siddur is saved", { siddurId: null }],
    ["the saved value names no offered siddur", { siddurId: "no-such-siddur" }],
  ])("no link when %s", (_, opts) => {
    show(opts);
    expect(screen.queryByTestId("link")).toBeNull();
  });
  it("no link on a screen wider than a phone", () => {
    phone = false;
    show();
    expect(screen.queryByTestId("link")).toBeNull();
  });
  it("the click is reported as a click in the menu", async () => {
    show();
    await userEvent.click(screen.getByTestId("link"));
    expect(events("nav_clicked")).toEqual([{ nav_location: "mobile_menu", item_type: "page", item_id: "my_siddur" }]);
  });
  it("opening the phone's menu is a click in the header; closing it is not", () => {
    setMobileMenuOpen(true);
    setMobileMenuOpen(false);
    expect(events("nav_clicked")).toEqual([{ nav_location: "header", item_type: "menu", item_id: "mobile_menu" }]);
  });
});

// @feature SHL-101 @feature ANL-018
describe("the menu note", () => {
  const note = () => screen.queryByTestId("my-siddur-menu-note");
  it("nothing armed, no note: backing out of login leaves nothing behind", () => {
    show();
    expect(note()).toBeNull();
    expect(menuNoteState()).toBeNull();
  });
  it("back from login with the choice saved, the note shows, and the save is reported once", () => {
    document.cookie = "siddur_saved=1; path=/";
    const view = show();
    expect(note()).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("data-noted", "true");
    view.rerender(tree());
    expect(events("action_completed")).toEqual([{ flow: "my_siddur", action: "siddur_saved", status: "success", item_type: "book", item_id: "Siddur Sefard" }]);
    expect(document.cookie).not.toContain("siddur_saved");
  });
  it("a signed-in Save arms it at once", () => {
    show();
    expect(note()).toBeNull();
    markMenuNotePending();
    return waitFor(() => expect(note()).toBeInTheDocument());
  });
  it("once it has shown, the server signal does not bring it back", async () => {
    markMenuNotePending();
    const view = show();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(note()).toBeNull();
    expect(menuNoteState()).toBe("done");
    view.unmount();
    document.cookie = "siddur_saved=1; path=/";
    show();
    expect(note()).toBeNull();
  });
  it("not for a reader with no saved siddur, even when armed", () => {
    markMenuNotePending();
    show({ signedIn: false });
    expect(note()).toBeNull();
  });
  it("the note is presented as a toast, and its × is how it ended", async () => {
    markMenuNotePending();
    show();
    expect(events("message_presented")).toEqual([{ project: "my_siddur", message_name: "siddur_saved_note", message_type: "toast" }]);
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(events("message_dismissed")).toEqual([{ project: "my_siddur", message_name: "siddur_saved_note", exit: "close_button" }]);
    expect(events("message_clicked")).toEqual([]);
  });
  it("closed by tapping the menu button", async () => {
    markMenuNotePending();
    show();
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(events("message_dismissed")).toEqual([{ project: "my_siddur", message_name: "siddur_saved_note", exit: "menu_opened" }]);
    expect(menuNoteState()).toBe("done");
  });
});
