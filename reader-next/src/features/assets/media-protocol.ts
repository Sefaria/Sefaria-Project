import { z } from "zod";

/** Experimental reader-next media capability. Asset scripts retain their closed sandbox. */
export const mediaRequest = z.object({
  type: z.literal("sefaria:media-ready"), v: z.literal(1), provider: z.literal("youtube"),
  videoId: z.string().regex(/^[A-Za-z0-9_-]{11}$/),
  duration: z.number().finite().positive().max(86400),
});
export type MediaRequest = z.infer<typeof mediaRequest>;
export const mediaCommand = z.object({ type: z.literal("seek"), seconds: z.number().finite().nonnegative() });
export const mediaHostAllowed = (host: string) => ["localhost", "127.0.0.1", "www.reader-next.cauldron.sefaria.org", "reader-next.cauldron.sefaria.org"].includes(host);

/** No elapsed-wall-time estimate. Unavailable or mismatching content clocks freeze the last cue. */
export function contentClock(time: number, duration: number, expected: number, state: number, held: boolean): number | null {
  if (held || !Number.isFinite(time) || !Number.isFinite(duration) || time < 0 || time > expected + 2) return null;
  if (Math.abs(duration - expected) > 3 || ![0, 1, 2, 5].includes(state)) return null;
  return time;
}
