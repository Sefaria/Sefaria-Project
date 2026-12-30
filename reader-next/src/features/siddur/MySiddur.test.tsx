import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { analyticsLog } from "~/lib/analytics";
import { versionTestId, type SiddurData } from "~/lib/siddur/books";
import { menuNoteState } from "~/lib/siddur/choice";
import { SIDDUR_BOOKS } from "~/lib/siddur/fixture";
import type { VersionSelection } from "~/lib/text/queries";
import { server } from "../../../test/msw/server";
import { resetPageCovers, usePageCover } from "../shell/page-cover";
import { siddurDataQuery } from "./data";
import { useMySiddurPanel } from "./MySiddur";
import { MySiddurSwitchAnnouncer, resetSwitchAnnouncement } from "./switched";

const navigate = vi.fn();
vi.mock("@tanstack/react-router", () => ({ useRouter: () => ({ navigate, history: window }) }));

const KORBANOT = "Siddur Sefard, Weekday Mincha, Korbanot";
const HERE = "/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3";
const openInPanel = vi.fn<(ref: string, versions: VersionSelection) => void>();
const hrefInPanel = vi.fn((ref: string, v: VersionSelection) => `/${ref.replace(/ /g, "_")}${v.translation ? `?ven=${v.translation.replace(/ /g, "_")}` : ""}`);

let phone = true;
let qc: QueryClient;
interface Opts { flag?: boolean; siddurId?: string | null }
function client({ flag = true, siddurId = null }: Opts = {}) {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(["remote-config"], flag ? { siddur_personalization: true } : {});
  qc.setQueryData<SiddurData>(siddurDataQuery.queryKey, { siddurId, siddurBooks: SIDDUR_BOOKS });
  return qc;
}
function Harness({ book = "Siddur Sefard", signedIn = false }: { book?: string; signedIn?: boolean }) {
  const s = useMySiddurPanel({ book, currentRef: () => `${KORBANOT} 3`, signedIn, openInPanel, hrefInPanel });
  return (
    <>
      <button type="button" data-testid="change" onClick={s.change}>Change</button>
      <output data-testid="panel" data-offered={String(s.offered)} data-active={String(s.active)}>{s.label}</output>
      {s.sheet}
    </>
  );
}
const Cover = ({ on }: { on: boolean }) => {
  const covered = usePageCover("promo", on);
  return <output data-testid="promo-covered">{String(covered)}</output>;
};
const tree = (props: Parameters<typeof Harness>[0] = {}, extra: React.ReactNode = null) => (
  <QueryClientProvider client={qc}>
    <Harness {...props} />
    <MySiddurSwitchAnnouncer />
    {extra}
  </QueryClientProvider>
);
const show = (props: Parameters<typeof Harness>[0] = {}, opts: Opts = {}, extra: React.ReactNode = null) => {
  client(opts);
  return render(tree(props, extra));
};
const sheet = () => screen.queryByTestId("my-siddur-sheet");
const cookies = () => Object.fromEntries(document.cookie.split(";").map((c) => c.trim().split("=")).filter(([k]) => k && k !== "csrftoken"));
const lands = (answer: { ref: string; how: string } | (() => Response)) => {
  const asked: URL[] = [];
  server.use(
    http.get("*/api/siddur/switch", ({ request }) => {
      asked.push(new URL(request.url));
      return typeof answer === "function" ? answer() : HttpResponse.json(answer);
    }),
  );
  return asked;
};
const events = (name?: string) =>
  analyticsLog.filter((e) => e.channel === "gtag" && (!name || e.name === name)).map((e) => {
    const { transport_type: _beacon, ...fields } = e.params ?? {};
    return { name: e.name, ...fields };
  });
const choose = async (nusach: string) => userEvent.click(screen.getByTestId(`nusach-${nusach}`));
const flush = () => act(async () => void (await new Promise((r) => setTimeout(r, 20))));

beforeEach(() => {
  phone = true;
  window.matchMedia = ((q: string) => ({ matches: phone, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
  document.cookie.split(";").forEach((c) => (document.cookie = `${c.split("=")[0]!.trim()}=; path=/; max-age=0`));
  document.cookie = "csrftoken=t; path=/";
  window.localStorage.clear();
  window.history.replaceState(null, "", HERE);
  analyticsLog.length = 0;
  resetPageCovers();
  resetSwitchAnnouncement();
  navigate.mockClear();
  openInPanel.mockClear();
  hrefInPanel.mockClear();
});
afterEach(() => vi.restoreAllMocks());

// @feature SHL-098
describe("My Siddur: when the sheet opens by itself", () => {
  it("on a siddur text, with no choice, nothing covering, never closed", () => {
    show();
    expect(sheet()).toBeInTheDocument();
    expect(screen.getByTestId("panel")).toHaveAttribute("data-active", "true");
    expect(screen.getByTestId("panel")).toHaveTextContent("Sefard · Standard");
  });
  it("not where no siddur text is showing, and then on the first one", () => {
    const view = show({ book: "Genesis" });
    expect(sheet()).toBeNull();
    expect(screen.getByTestId("panel")).toHaveAttribute("data-offered", "false");
    view.rerender(tree({ book: "Siddur Sefard" }));
    expect(sheet()).toBeInTheDocument();
  });
  it("not when a choice is known", () => {
    show({}, { siddurId: "chabad-weekday" });
    expect(sheet()).toBeNull();
  });
  it("a stored choice that names no offered siddur is no choice", () => {
    show({}, { siddurId: "no-such-siddur" });
    expect(sheet()).toBeInTheDocument();
  });
  it("not once closed this visit", () => {
    document.cookie = "siddur_picker_seen=1; path=/";
    show();
    expect(sheet()).toBeNull();
  });
  it("not while something else covers the page; then once it is uncovered", () => {
    client();
    const view = render(tree({}, <Cover on />));
    expect(sheet()).toBeNull();
    view.rerender(tree({}, <Cover on={false} />));
    expect(sheet()).toBeInTheDocument();
  });
  it("covers the page while it shows, so anything else waits, and lets go when it closes", async () => {
    show({}, {}, <Cover on={false} />);
    expect(screen.getByTestId("promo-covered")).toHaveTextContent("true");
    await userEvent.click(screen.getByTestId("my-siddur-close"));
    expect(screen.getByTestId("promo-covered")).toHaveTextContent("false");
  });
  it("not in the server render, where neither the screen nor what covers the page is known", () => {
    client();
    const html = renderToString(tree());
    expect(html).not.toContain("my-siddur-sheet");
    expect(html).toContain('data-offered="true"'); // the reader bar's button is already the siddur's
    expect(html).toContain('data-active="false"');
  });
  it("nothing while the switch is off", () => {
    show({}, { flag: false });
    expect(sheet()).toBeNull();
    expect(screen.getByTestId("panel")).toHaveAttribute("data-offered", "false");
  });
  it("nothing on a screen wider than a phone", () => {
    phone = false;
    show();
    expect(sheet()).toBeNull();
    expect(screen.getByTestId("panel")).toHaveAttribute("data-active", "false");
  });
  it("× marks it seen for the visit, keeps the page, and it stays closed even without cookies", async () => {
    const view = show();
    await userEvent.click(screen.getByTestId("my-siddur-close"));
    expect(sheet()).toBeNull();
    expect(cookies()).toEqual({ siddur_picker_seen: "1" });
    expect(openInPanel).not.toHaveBeenCalled();
    document.cookie = "siddur_picker_seen=; path=/; max-age=0";
    view.rerender(tree());
    expect(sheet()).toBeNull();
  });
  it("Change opens it, preselected to the page and not to the saved choice", async () => {
    show({ signedIn: true }, { siddurId: "chabad-weekday" });
    expect(sheet()).toBeNull();
    await userEvent.click(screen.getByTestId("change"));
    expect(sheet()).toBeInTheDocument();
    expect((screen.getByTestId("nusach-sefard") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByTestId(versionTestId("Siddur Sefard")) as HTMLInputElement).checked).toBe(true);
  });
});

// @feature SHL-099
describe("My Siddur: choosing", () => {
  it("Continue on the open siddur keeps the choice for the visit and does not navigate", async () => {
    const asked = lands({ ref: "x", how: "prayer" });
    show();
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    expect(cookies().siddur_choice).toBe("sefard-standard");
    expect(sheet()).toBeNull();
    await flush();
    expect(asked).toHaveLength(0);
    expect(openInPanel).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
  });
  it("Continue while signed in opens the chosen siddur and leaves the profile as it is", async () => {
    const posted = vi.fn();
    server.use(http.post("*/api/profile", () => (posted(), HttpResponse.json({}))));
    lands({ ref: "Weekday Siddur Chabad, Mincha", how: "prayer" });
    show({ signedIn: true });
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    await waitFor(() => expect(openInPanel).toHaveBeenCalledTimes(1));
    expect(posted).not.toHaveBeenCalled();
    expect(qc.getQueryData<SiddurData>(siddurDataQuery.queryKey)?.siddurId).toBeNull();
    expect(cookies()).toEqual({ siddur_picker_seen: "1" });
  });
  it("another siddur: asks where the ref being read lands, opens it in the panel with its pinned version, and announces it", async () => {
    const asked = lands({ ref: "Siddur Edot HaMizrach, Weekday Mincha, Offerings", how: "prayer" });
    show();
    await choose("edot");
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    expect(sheet()).toBeNull();
    await waitFor(() => expect(openInPanel).toHaveBeenCalledTimes(1));
    expect(asked[0]!.pathname).toBe("/api/siddur/switch");
    expect(asked[0]!.searchParams.get("ref")).toBe(`${KORBANOT} 3`);
    expect(asked[0]!.searchParams.get("book")).toBe("Siddur Edot HaMizrach");
    expect(openInPanel).toHaveBeenCalledWith("Siddur Edot HaMizrach, Weekday Mincha, Offerings", { translation: "english|Sefaria Community Translation" });
    expect(screen.getByTestId("my-siddur-switched")).toHaveAttribute("data-switch-how", "prayer");
    expect(screen.getByTestId("my-siddur-switched")).toHaveTextContent("Opened in your siddur");
    expect(screen.getByTestId("my-siddur-switched")).toHaveAttribute("role", "status");
  });
  it("a `book` result opens the table of contents through the router, and is still announced there", async () => {
    lands({ ref: "Weekday Siddur Chabad", how: "book" });
    const view = show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith({ href: "/Weekday_Siddur_Chabad", replace: true }));
    expect(openInPanel).not.toHaveBeenCalled();
    // the text panel is gone on the table of contents; the shell's announcer is not
    view.rerender(<QueryClientProvider client={qc}><MySiddurSwitchAnnouncer /></QueryClientProvider>);
    expect(screen.getByTestId("my-siddur-switched")).toHaveAttribute("data-switch-how", "book");
  });
  it.each([
    ["fails", () => HttpResponse.error()],
    ["is refused", () => HttpResponse.json({ error: "no" })],
  ])("when the lookup %s, the reader stays where they are", async (_, answer) => {
    const asked = lands(answer);
    show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    await waitFor(() => expect(asked).toHaveLength(1));
    await flush();
    expect(openInPanel).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    expect(screen.queryByTestId("my-siddur-switched")).toBeNull();
  });
});

// @feature SHL-099 @feature ANL-018
describe("My Siddur: Save to my account, signed in", () => {
  const saved = { name: "action_completed", flow: "my_siddur", action: "siddur_saved", item_type: "book", item_id: "Siddur Sefard" };
  it("saves to the profile; the menu note and the report wait for the server's answer", async () => {
    let answer!: () => void;
    let body = "";
    server.use(
      http.post("*/api/profile", async ({ request }) => {
        body = await request.text();
        await new Promise<void>((r) => (answer = r));
        return HttpResponse.json({ slug: "reader-one" });
      }),
    );
    show({ signedIn: true });
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    expect(sheet()).toBeNull();
    await waitFor(() => expect(body).not.toBe(""));
    expect(JSON.parse(new URLSearchParams(body).get("json")!)).toEqual({ settings: { siddur: "sefard-standard" } });
    expect(menuNoteState()).toBeNull();
    expect(events("action_completed")).toEqual([]);
    answer();
    await waitFor(() => expect(menuNoteState()).toBe("pending"));
    expect(events("action_completed")).toEqual([{ ...saved, status: "success" }]);
    expect(qc.getQueryData<SiddurData>(siddurDataQuery.queryKey)?.siddurId).toBe("sefard-standard");
  });
  it.each([
    ["http_500", () => new HttpResponse(null, { status: 500 })],
    ["network_error", () => HttpResponse.error()],
    ["unknown", () => HttpResponse.json({ error: "You must be logged in to update your profile." })],
  ])("no note when the save fails, and the failure is reported: %s", async (error, answer) => {
    server.use(http.post("*/api/profile", answer));
    show({ signedIn: true });
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    await waitFor(() => expect(events("action_completed")).toEqual([{ ...saved, status: "failure", error }]));
    expect(menuNoteState()).toBeNull();
  });
  it.each([false, true])("Continue without saving never reports a save (signed in: %s)", async (signedIn) => {
    show({ signedIn });
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    await flush();
    expect(events("action_completed")).toEqual([]);
  });
});

// @feature SHL-099
describe("My Siddur: Save to my account, signed out", () => {
  // this client's own login page, with the whole chain: login → Django saves the choice → back to the prayer
  const loginNext = () => {
    expect(navigate).toHaveBeenCalledTimes(1);
    const url = new URL((navigate.mock.calls[0]![0] as { href: string }).href, "https://www.sefaria.org");
    expect(url.pathname).toBe("/login");
    const saveUrl = new URL(url.searchParams.get("next")!, "https://www.sefaria.org");
    expect(saveUrl.pathname).toBe("/api/siddur/save-choice");
    return saveUrl.searchParams;
  };
  it("same siddur: next is the current page; the sheet stays up, its buttons off", async () => {
    show();
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    expect(screen.getByTestId("my-siddur-save")).toHaveAttribute("aria-disabled", "true"); // no flash of the siddur on the way out
    await waitFor(() => expect(navigate).toHaveBeenCalled());
    const params = loginNext();
    expect(params.get("siddur")).toBe("sefard-standard");
    expect(params.get("next")).toBe(HERE);
    expect(cookies().siddur_choice).toBe("sefard-standard"); // what save-choice checks the link against
    expect(sheet()).toBeInTheDocument();
  });
  it("another siddur: next is where the reader lands in it, Koren semicolon included", async () => {
    lands({ ref: "The Koren Shalem Siddur; Ashkenaz, Weekdays, Minha for Weekdays", how: "prayer" });
    show();
    await choose("ashkenaz");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    await waitFor(() => expect(navigate).toHaveBeenCalled());
    const params = loginNext();
    expect(params.get("siddur")).toBe("ashkenaz-koren");
    expect(params.get("next")).toContain("/The_Koren_Shalem_Siddur;_Ashkenaz");
    expect(openInPanel).not.toHaveBeenCalled();
  });
  // @feature SHL-079
  it("in a Social room, the login page and the way back from it stay in the room", async () => {
    const ROOM = "social.room.abcdefgh";
    window.history.replaceState(null, "", `${HERE}${HERE.includes("?") ? "&" : "?"}ctx=${ROOM}`);
    lands({ ref: "Weekday Siddur Chabad", how: "book" });
    show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    await waitFor(() => expect(navigate).toHaveBeenCalled());
    expect(loginNext().get("next")).toBe(`/Weekday_Siddur_Chabad?ctx=${ROOM}`);
    expect((navigate.mock.calls[0]![0] as { href: string }).href).toMatch(new RegExp(`[?&]ctx=${ROOM}$`));
  });
  it("in a Social room, a `book` landing opens the table of contents in the room", async () => {
    window.history.replaceState(null, "", `${HERE}${HERE.includes("?") ? "&" : "?"}ctx=social.room.abcdefgh`);
    lands({ ref: "Weekday Siddur Chabad", how: "book" });
    show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith({ href: "/Weekday_Siddur_Chabad?ctx=social.room.abcdefgh", replace: true }));
  });
  it("a `book` landing comes back to the siddur's table of contents", async () => {
    lands({ ref: "Weekday Siddur Chabad", how: "book" });
    show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    await waitFor(() => expect(navigate).toHaveBeenCalled());
    expect(loginNext().get("next")).toBe("/Weekday_Siddur_Chabad");
  });
  it("when the lookup fails, login still opens, and leads back to the current page", async () => {
    lands(() => HttpResponse.error());
    show();
    await choose("chabad");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    await waitFor(() => expect(navigate).toHaveBeenCalled());
    expect(loginNext().get("next")).toBe(HERE);
  });
});

// @feature ANL-018
describe("My Siddur: the sheet's analytics", () => {
  it("the sheet is presented once, as a modal", () => {
    const view = show();
    view.rerender(tree());
    expect(events()).toEqual([{ name: "message_presented", project: "my_siddur", message_name: "siddur_picker", message_type: "modal", message_view_id: expect.any(String) }]);
  });
  it("every tap on an option is one click, and what gets selected on its own sends nothing", async () => {
    show();
    const { message_view_id } = events()[0] as unknown as { message_view_id: string };
    await choose("ashkenaz"); // also selects Koren
    await userEvent.click(screen.getByTestId(versionTestId("Siddur Ashkenaz")));
    await choose("edot");
    await choose("chabad");
    await choose("sefard");
    await userEvent.click(screen.getByTestId(versionTestId("Weekday Siddur Sefard Linear")));
    const clicks = events("message_clicked");
    expect(clicks[0]).toEqual({ name: "message_clicked", project: "my_siddur", message_name: "siddur_picker", message_view_id, element_type: "radio_button", element_value: "ashkenaz" });
    expect(clicks.map((e) => (e as { element_value?: string }).element_value)).toEqual(["ashkenaz", "ashkenaz_metsuda", "edot_hamizrach", "chabad", "sefard", "sefard_weekday_linear"]);
    expect(events("message_dismissed")).toEqual([]);
  });
  it.each([
    ["my-siddur-save", "save_to_my_account"],
    ["my-siddur-continue", "continue_without_saving"],
  ])("%s is a click that ends the sheet", async (testId, value) => {
    server.use(http.post("*/api/profile", () => HttpResponse.json({})));
    show({ signedIn: true });
    const { message_view_id } = events()[0] as unknown as { message_view_id: string };
    await userEvent.click(screen.getByTestId(testId));
    expect(events("message_clicked")).toEqual([expect.objectContaining({ element_type: "button", element_value: value })]);
    expect(events("message_dismissed")).toEqual([{ name: "message_dismissed", project: "my_siddur", message_name: "siddur_picker", message_view_id, exit: value }]);
  });
  it.each([
    ["close_button", () => userEvent.click(screen.getByTestId("my-siddur-close"))],
    ["background_clicked", () => userEvent.click(screen.getByTestId("my-siddur-overlay"))],
    ["escape_key", async () => void fireEvent.keyDown(screen.getByTestId("my-siddur-sheet"), { key: "Escape" })],
    ["escape_key", async () => void fireEvent.keyDown(document.body, { key: "Escape" })],
    ["page_closed", async () => void act(() => void window.dispatchEvent(new Event("pagehide")))],
  ])("exit = %s, also after tapping an option", async (exit, leave) => {
    const view = show();
    await choose("edot");
    await leave();
    view.unmount();
    expect(events("message_dismissed").map((e) => (e as { exit?: string }).exit)).toEqual([exit]);
    expect(events("message_clicked")).toHaveLength(1);
  });
  it("a sheet that goes away with its page was navigated away from", async () => {
    const view = show();
    view.unmount();
    expect(events("message_dismissed").map((e) => (e as { exit?: string }).exit)).toEqual(["navigated"]);
  });
  it("Change is a click in the reader", async () => {
    show({ signedIn: true }, { siddurId: "chabad-weekday" });
    await userEvent.click(screen.getByTestId("change"));
    expect(events("element_clicked")).toEqual([{ name: "element_clicked", flow: "reader", element_type: "button", element_value: "change_siddur", item_type: "setting", item_id: "my_siddur" }]);
  });
});
