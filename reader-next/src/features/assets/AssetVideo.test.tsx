import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AssetVideo } from "./AssetVideo";
import * as protocol from "./media-protocol";

const VIDEO = "_Rzp6vC-cgI";
const ASK = { type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: VIDEO, duration: 234 };
const KEY = "feature.reader.labs.asset_video";

/** The page's requests to YouTube: the API script and the player's frame. */
const youtube = () => [...document.querySelectorAll("script, iframe, link, img")].filter((e) => /youtu|ytimg|googlevideo/.test(e.getAttribute("src") ?? e.getAttribute("href") ?? ""));

function show(remote?: Record<string, unknown>) {
  const qc = new QueryClient();
  if (remote) qc.setQueryData(["remote-config"], remote);
  const assetFrame = document.body.appendChild(document.createElement("iframe"));
  const toAsset = vi.spyOn(assetFrame.contentWindow!, "postMessage").mockImplementation(() => {});
  render(
    <QueryClientProvider client={qc}>
      <AssetVideo frame={{ current: assetFrame }} allowedRefs={[]} />
    </QueryClientProvider>,
  );
  const ask = (data: unknown = ASK, source: Window | null = assetFrame.contentWindow) => act(() => void window.dispatchEvent(new MessageEvent("message", { data, source })));
  return { qc, ask, toAsset };
}

// @feature SHL-093 Asset panel
describe("AssetVideo", () => {
  let onError: (e: { data: number }) => void;
  beforeEach(() => {
    vi.spyOn(protocol, "videoOnByDefault").mockReturnValue(false); // a site outside the test hosts
    window.YT = {
      Player: class {
        constructor(_: HTMLElement, o: { events: { onError: typeof onError } }) {
          onError = o.events.onError;
        }
        getCurrentTime = () => 0;
        getDuration = () => 234;
        getPlayerState = () => 5;
        getVideoUrl = () => `https://www.youtube.com/watch?v=${VIDEO}`;
        seekTo = () => {};
        destroy = () => {};
      },
    };
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    document.body.replaceChildren();
    delete window.YT;
  });

  it("switched off: one line and a link to the video, no player offered, and the asset is not connected", () => {
    const { ask, toAsset } = show();
    expect(screen.queryByRole("region")).toBeNull(); // an asset that asks for no video shows nothing
    ask();
    expect(screen.getByText("The video cannot play here.")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Watch on YouTube" });
    expect(link).toHaveAttribute("href", `https://www.youtube.com/watch?v=${VIDEO}`);
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.queryByRole("button")).toBeNull();
    expect(toAsset).not.toHaveBeenCalled();
    expect(youtube()).toEqual([]);
  });

  it("switched off: a request with a bad video id, or from another window, still shows nothing", () => {
    const { ask } = show();
    ask({ ...ASK, videoId: "https://evil.test" });
    ask(ASK, window);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("switched on by remote config: nothing from YouTube until the button is pressed, then its player", async () => {
    const { ask, toAsset } = show({ [KEY]: true });
    ask();
    expect(toAsset).toHaveBeenCalledWith(expect.objectContaining({ type: "sefaria:media-connect" }), "*", expect.anything());
    expect(youtube()).toEqual([]);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Load YouTube video" })));
    expect(youtube().map((e) => e.getAttribute("src"))).toEqual([expect.stringMatching(`^https://www\\.youtube\\.com/embed/${VIDEO}\\?`)]);
  });

  it("turned off while playing: the player goes and the message comes", async () => {
    const { ask, qc } = show({ [KEY]: true });
    ask();
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Load YouTube video" })));
    await act(async () => void qc.setQueryData(["remote-config"], { [KEY]: false }));
    expect(youtube()).toEqual([]);
    expect(screen.getByText("The video cannot play here.")).toBeInTheDocument();
  });

  it("the switch arriving after the asset asked: the asset is connected then", async () => {
    const { ask, qc, toAsset } = show();
    ask();
    await act(async () => void qc.setQueryData(["remote-config"], { [KEY]: true }));
    expect(toAsset).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Load YouTube video" })).toBeInTheDocument();
  });

  it.each([
    [100, "This video was removed from YouTube or is private.", false],
    [101, "This video was removed, or plays only on YouTube.", true],
    [150, "This video was removed, or plays only on YouTube.", true],
    [5, "Video could not load", true],
  ])("YouTube's error %i: says %s", async (code, text, linked) => {
    const { ask } = show({ [KEY]: true });
    ask();
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Load YouTube video" })));
    act(() => onError({ data: code }));
    expect(screen.getByRole("status")).toHaveTextContent(text);
    expect(screen.queryByRole("link", { name: "Watch on YouTube" }) !== null).toBe(linked);
    expect(screen.queryByRole("button", { name: /Hold sync/ })).toBeNull();
  });
});
