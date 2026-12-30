/**
 * The fixture experiment of the reader experiments e2e spec (e2e/experiments.spec.ts): a catalogue row in the shape Django's
 * GET /api/experiments answers (experiments/views.py), for the sample experiment the reader ships (src/experiments/sample_reading_time),
 * live and enterable by anyone. A test overrides what it needs (`row({ status: "paused", can_enter: false })`).
 */
export const SLUG = "sample_reading_time";
export const row = (over: Record<string, unknown> = {}) => ({
  slug: SLUG,
  title: { en: "Reading time", he: "זמן קריאה" },
  pitch: { en: "How long a section takes to read.", he: "כמה זמן לוקח לקרוא פרק." },
  description: { en: "Shows an estimated reading time beside the text.", he: "מציג זמן קריאה משוער ליד הטקסט." },
  data_notice: { en: "Nothing.", he: "דבר." },
  image_url: null,
  owner: { name: "Sefaria Labs" },
  status: "live",
  requires_signin: false,
  stores_data: false,
  start_path: "/Genesis.1",
  kind: "builtin",
  live_at: null,
  ends_at: null,
  can_enter: true,
  reason: null,
  enrolled: false,
  voted: false,
  stats: null,
  listed: true,
  ...over,
});

