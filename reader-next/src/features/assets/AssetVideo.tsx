import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { MAX_HIGHLIGHTS_PER_SECOND, rateLimiter } from "~/lib/assets/protocol";
import { useLab } from "~/features/reader-state/labs";
import { contentClock, mediaCommand, mediaRequest, videoErrorKind, videoOnByDefault, watchUrl, type MediaRequest, type VideoError } from "./media-protocol";
import { createMediaHighlighter, mediaHighlight } from "./media-highlight";
import styles from "./AssetPanel.module.css";

interface Player {
  getCurrentTime(): number;
  getDuration(): number;
  getPlayerState(): number;
  getVideoUrl(): string;
  seekTo(seconds: number, allowSeekAhead: boolean): void;
  destroy(): void;
}
interface YouTubeApi {
  Player: new (element: HTMLElement, options: {
    events: { onReady: () => void; onStateChange: () => void; onError: (event: { data: number }) => void };
  }) => Player;
}
declare global { interface Window { YT?: YouTubeApi; onYouTubeIframeAPIReady?: () => void } }
let apiPromise: Promise<YouTubeApi> | undefined;
function youtubeApi(): Promise<YouTubeApi> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (apiPromise) return apiPromise;
  apiPromise = new Promise((resolve, reject) => {
    const previous = window.onYouTubeIframeAPIReady;
    const timer = window.setTimeout(() => { apiPromise = undefined; reject(new Error("YouTube did not load")); }, 20000);
    window.onYouTubeIframeAPIReady = () => {
      window.clearTimeout(timer);
      previous?.();
      if (window.YT?.Player) resolve(window.YT);
    };
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => { window.clearTimeout(timer); apiPromise = undefined; reject(new Error("YouTube did not load")); };
    document.head.append(script);
  });
  return apiPromise;
}

const TEXT = {
  en: {
    ready: "Ready", playing: "Sources follow the song", paused: "Paused", waiting: "Waiting for the song", held: "Sync held", ended: "Ended",
    error: "Video could not load", removed: "This video was removed from YouTube or is private.", blocked: "This video was removed, or plays only on YouTube.",
    off: "The video cannot play here.", watch: "Watch on YouTube",
  },
  he: {
    ready: "מוכן", playing: "המקורות עוקבים אחר השיר", paused: "מושהה", waiting: "ממתין לסרטון", held: "הסנכרון מושהה", ended: "הסתיים",
    error: "הסרטון לא נטען", removed: "הסרטון הוסר מ־YouTube או שהוא פרטי.", blocked: "הסרטון הוסר, או שהוא מתנגן רק ב־YouTube.",
    off: "אי אפשר לנגן את הסרטון כאן.", watch: "לצפייה ב־YouTube",
  },
};
type Status = "ready" | "playing" | "paused" | "waiting" | "held" | "ended" | VideoError;

/**
 * A host-owned player: a private port carries only its clock and bounded seek commands. Behind the `asset_video` lab (on by default on
 * the reader's test hosts only); switched off, an asset that asks for a video gets one line and a link to it, and nothing is loaded from
 * YouTube. Switched on, nothing is loaded before the viewer presses the button.
 */
export function AssetVideo({ frame, targetPanelId, allowedRefs }: { frame: RefObject<HTMLIFrameElement | null>; targetPanelId?: string; allowedRefs: readonly string[] }) {
  const highlighter = useMemo(createMediaHighlighter, []);
  const target = useRef({ targetPanelId, allowedRefs });
  target.current = { targetPanelId, allowedRefs };
  useEffect(() => { highlighter.clear(); }, [targetPanelId, allowedRefs, highlighter]);
  const he = useInterfaceLang() === "hebrew";
  const text = TEXT[he ? "he" : "en"];
  // nothing is drawn before the asset asks, so the server (which has no window) and the browser agree
  const allowed = useLab("asset_video", typeof window !== "undefined" && videoOnByDefault(window.location.hostname));
  const [request, setRequest] = useState<MediaRequest | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [held, setHeld] = useState(false);
  const [status, setStatus] = useState<Status>("ready");
  const holder = useRef<HTMLDivElement>(null);
  const player = useRef<Player | null>(null);
  const port = useRef<MessagePort | null>(null);
  const asked = useRef<MediaRequest | null>(null);
  const hold = useRef(false);
  hold.current = held;

  useEffect(() => {
    const allow = rateLimiter(4);
    const allowHighlight = rateLimiter(MAX_HIGHLIGHTS_PER_SECOND);
    const receive = (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || port.current || !allow()) return;
      const parsed = mediaRequest.safeParse(event.data);
      if (!parsed.success) return;
      asked.current = parsed.data;
      setRequest(parsed.data);
      if (allowed) connect(parsed.data);
    };
    const connect = (video: MediaRequest) => {
      // Media-only paint styles do not belong in an ordinary text page's initial CSS.
      void import("./media-highlight.css");
      const channel = new MessageChannel();
      port.current = channel.port1;
      channel.port1.onmessage = (message: MessageEvent) => {
        const highlight = mediaHighlight.safeParse(message.data);
        if (highlight.success) {
          if (!allowHighlight()) return;
          if (highlight.data.type === "clear-highlight") highlighter.clear();
          else if (!hold.current && target.current.allowedRefs.includes(highlight.data.ref)) {
            highlighter.set(highlight.data);
            highlighter.refresh(target.current.targetPanelId, target.current.allowedRefs);
          }
          return;
        }
        if (!allow()) return;
        const command = mediaCommand.safeParse(message.data);
        if (!command.success || command.data.seconds > video.duration || hold.current) return;
        player.current?.seekTo(command.data.seconds, true);
      };
      frame.current!.contentWindow!.postMessage({ type: "sefaria:media-connect", v: 1, wordHighlight: typeof CSS !== "undefined" && !!CSS.highlights && typeof Highlight !== "undefined" }, "*", [channel.port2]);
    };
    // the asset may have asked before the switch was known
    if (allowed && asked.current && frame.current?.contentWindow) connect(asked.current);
    window.addEventListener("message", receive);
    return () => { window.removeEventListener("message", receive); port.current?.close(); port.current = null; highlighter.clear(); };
  }, [allowed, frame, highlighter]);

  // switched off while open: the player goes, and only another press brings one back
  useEffect(() => {
    if (allowed) return;
    setEnabled(false);
    setHeld(false);
    setStatus("ready");
  }, [allowed]);

  useEffect(() => {
    if (!allowed || !enabled || !request || !holder.current) return;
    let live = true;
    let ready = false;
    let failed = false;
    let lastTime = 0;
    const container = holder.current;
    const tick = () => {
      const p = player.current;
      if (!p || !ready || failed) return;
      const state = p.getPlayerState();
      let sameVideo = false;
      try { sameVideo = new URL(p.getVideoUrl()).searchParams.get("v") === request.videoId; } catch { /* not ready */ }
      const time = sameVideo ? contentClock(p.getCurrentTime(), p.getDuration(), request.duration, state, hold.current) : null;
      if (time !== null) { lastTime = time; highlighter.refresh(target.current.targetPanelId, target.current.allowedRefs); }
      else highlighter.clear();
      const mode: Status = hold.current ? "held" : time === null ? "waiting" : state === 1 ? "playing" : state === 0 ? "ended" : "paused";
      setStatus(mode);
      port.current?.postMessage({ type: "clock", v: 1, videoId: request.videoId, time: lastTime, state: mode });
    };
    const fail = (kind: VideoError) => {
      failed = true;
      highlighter.clear();
      setStatus(kind);
      port.current?.postMessage({ type: "clock", v: 1, videoId: request.videoId, time: lastTime, state: "error" });
    };
    void youtubeApi().then((api) => {
      if (!live) return;
      const iframe = document.createElement("iframe");
      iframe.title = he ? "סרטון YouTube מקושר" : "Linked YouTube video";
      iframe.src = `https://www.youtube.com/embed/${request.videoId}?enablejsapi=1&playsinline=1&rel=0&origin=${encodeURIComponent(window.location.origin)}`;
      iframe.referrerPolicy = "strict-origin-when-cross-origin";
      iframe.allow = "autoplay; encrypted-media; fullscreen; picture-in-picture";
      iframe.allowFullscreen = true;
      container.append(iframe);
      player.current = new api.Player(iframe, { events: {
        onReady: () => { ready = true; tick(); }, onStateChange: tick,
        onError: (event) => fail(videoErrorKind(event.data)),
      } });
    }).catch(() => { if (live) fail("error"); });
    const timer = window.setInterval(tick, 250);
    return () => { live = false; window.clearInterval(timer); player.current?.destroy(); player.current = null; container.replaceChildren(); };
  }, [allowed, enabled, request, he, highlighter]);

  if (!request) return null;
  const watch = <a className={styles.videoLink} href={watchUrl(request.videoId)} target="_blank" rel="noopener noreferrer">{text.watch}</a>;
  // keyed: the player's cleanup empties its holder, which must not be an element drawn again for this line
  if (!allowed) return <section key="off" className={styles.video} aria-label={he ? "סרטון" : "Video"}><div className={styles.videoTools}><span>{text.off}</span>{watch}</div></section>;
  const failed = status === "error" || status === "removed" || status === "blocked";
  return <section className={styles.video} aria-label={he ? "נגן מסונכרן" : "Synced video"}>
    {!enabled ? <button className={styles.videoLoad} onClick={() => setEnabled(true)}>{he ? "טעינת הסרטון מ־YouTube" : "Load YouTube video"}</button> : <div ref={holder} className={styles.videoPlayer} />}
    <div className={styles.videoTools}>
      <span role="status">{text[status]}</span>
      {(status === "error" || status === "blocked") && watch}
      {enabled && !failed && <button aria-pressed={held} onClick={() => setHeld(!held)}>{held ? (he ? "חזרה לסנכרון" : "Resume sync") : (he ? "פרסומת? השהיית סנכרון" : "Ad playing? Hold sync")}</button>}
    </div>
  </section>;
}
