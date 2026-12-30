import { z } from "zod";

/** What an asset may ask of the reader's own YouTube player. Asset scripts retain their closed sandbox. */
export const mediaRequest = z.object({
  type: z.literal("sefaria:media-ready"), v: z.literal(1), provider: z.literal("youtube"),
  videoId: z.string().regex(/^[A-Za-z0-9_-]{11}$/),
  duration: z.number().finite().positive().max(86400),
});
export type MediaRequest = z.infer<typeof mediaRequest>;
export const mediaCommand = z.object({ type: z.literal("seek"), seconds: z.number().finite().nonnegative() });
/** The reader's test hosts, where the `asset_video` lab (src/lib/labs.ts) is on by default. Everywhere else it is off until switched on. */
export const videoOnByDefault = (host: string) => ["localhost", "127.0.0.1", "www.reader-next.cauldron.sefaria.org", "reader-next.cauldron.sefaria.org"].includes(host);

/** The video's own page, for a viewer who cannot play it here. */
export const watchUrl = (videoId: string) => `https://www.youtube.com/watch?v=${videoId}`;

export type VideoError = "removed" | "blocked" | "error";
/** YouTube's onError code: 100 = removed or private; 101 and 150 = it may not play on other sites, which
 * is also what YouTube answers today for many videos that no longer exist, so the message for "blocked" must say both. */
export const videoErrorKind = (code: number | undefined): VideoError => (code === 100 ? "removed" : code === 101 || code === 150 ? "blocked" : "error");

/** No elapsed-wall-time estimate. Unavailable or mismatching content clocks freeze the last cue. */
export function contentClock(time: number, duration: number, expected: number, state: number, held: boolean): number | null {
  if (held || !Number.isFinite(time) || !Number.isFinite(duration) || time < 0 || time > expected + 2) return null;
  if (Math.abs(duration - expected) > 3 || ![0, 1, 2, 5].includes(state)) return null;
  return time;
}
