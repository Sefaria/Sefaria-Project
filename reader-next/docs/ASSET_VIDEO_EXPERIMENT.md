# Reader-next asset video experiment

An interactive asset can request a host-owned YouTube player above its sandboxed annotation frame. The host sends playback position through a separate private MessagePort. The existing SefariaLink protocol still moves the linked text panel.

The asset frame keeps its existing CSP, opaque origin and sandbox attributes.

## The switch

The player is a lab of its own, `asset_video` (`src/lib/labs.ts`), separate from `linked_panels`: turning it off leaves assets on.

| Where | Player |
| --- | --- |
| localhost, 127.0.0.1 and the two reader-next.cauldron.sefaria.org hostnames (`videoOnByDefault`) | on |
| Everywhere else, sefaria.org included | off |
| Remote config `feature.reader.labs.asset_video` (bool, active) is `true` or `false` | that value, on every host |

To turn it on for a site, add that entry in Django admin (`/admin/remote_config/remoteconfigentry/`) as `true`; to turn it off, set it to `false`. Neither needs a deployment, but a saved entry reaches only the Django process that served the save: restart the web pods for every page load to see it ([DEPLOYMENT.md](DEPLOYMENT.md), "Kill switch and rollback"). A page that is already open keeps its answer until it is reloaded. Prefer the remote entry to `PUBLIC_LABS`, which also works: a site switched on by `PUBLIC_LABS` stays on if remote config cannot be read.

Switched off, an asset that asks for a video gets one line, "The video cannot play here.", and a link to the video on YouTube. The reader loads nothing from YouTube and does not answer the asset's request, so the asset runs without a clock and its own controls still move the linked text.

Whether sefaria.org may show YouTube's player, with its cookies and advertisements, is not decided; the switch stays off there until it is.

## Connection

The asset posts to its parent:

```js
{type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: "abcdefghijk", duration: 234}
```

The reader accepts this only from its own asset iframe, validates the request, and, where the player is switched on, returns `sefaria:media-connect` with a MessagePort. The viewer then clicks **Load YouTube video**. Only the official YouTube iframe API and the validated 11-character video ID are used. Arbitrary script and frame URLs are not accepted.

The port sends `{type: "clock", v: 1, videoId, time, state}` four times per second. States are `playing`, `paused`, `waiting`, `held`, `ended`, and `error`. Position always comes from the player; there is no wall-clock extrapolation. The asset can request `{type: "seek", seconds}` within the declared duration. Requests are rate-limited and ignored during a manual hold.

The player is a sibling of the asset frame, and remains mounted while references change. Closing or replacing the asset destroys the player and closes its port.

## A video that cannot play

| YouTube's `onError` | Message |
| --- | --- |
| 100 | This video was removed from YouTube or is private. |
| 101, 150 | This video was removed, or plays only on YouTube. (with the link) |
| Any other, or the API did not load | Video could not load (with the link) |

YouTube answers 150 for a video id that does not exist (checked 2026-12-30), as well as for one its owner keeps from other sites, so that message covers both. The asset gets the clock state `error`, and its sources can still be stepped through by hand.

## What YouTube loads and stores

Measured on 2026-12-30 with a new Chromium profile that allows third-party cookies, one video, signed out.

- **Before the button is pressed:** no request to YouTube or Google, no cookie of theirs.
- **After it, before playing:** `youtube.com` sets `YSC` (session), and `VISITOR_INFO1_LIVE`, `VISITOR_PRIVACY_METADATA`, `__Secure-YNID` and `__Secure-ROLLOUT_TOKEN` (180 days). Requests also go to google.com, gstatic.com, ytimg.com, ggpht.com and googleapis.com.
- **After playing:** also googlevideo.com, a `google.com/pagead` request and a short-lived `doubleclick.net` `test_cookie`.
- **`www.youtube-nocookie.com`:** its frame works with this player (the text follows the video), but the same `youtube.com` cookies are set, because the answer to `https://www.youtube.com/iframe_api` sets them itself, and `www.youtube-nocookie.com/iframe_api` does not exist (404). The nocookie frame alone, without that script, set no cookies while playing. Dropping them therefore needs the reader to talk to the frame without YouTube's API script, not only another hostname.

## Following sung source words

The connection reports `wordHighlight: true` when the browser supports CSS Custom Highlights. The same private media port accepts:

```js
{type: "highlight", ref: "Mishnah Yoma 5:3", quote: "אחת אחת ואחת", occurrence: 0, word: 2}
{type: "clear-highlight"}
```

`word` is a zero-based word index inside the exact quote; omit it to highlight only the phrase. `occurrence` distinguishes repeated occurrences of the whole quote, starting at zero. Matching ignores vowel points and punctuation, spans inline markup, and skips footnotes. Rendering preserves the original text and vowel points, using a pale phrase highlight and a stronger current-word highlight.

Only a ref in the asset's validated manifest can be highlighted, and only inside its linked text panel. Instructions carry text, never HTML or selectors. Quotes are bounded to 700 characters, word indices to 150, occurrence indices to 100, and messages to 12 per second. Missing source wording yields no highlight. Unsupported browsers retain ordinary source navigation. Long passages scroll within the linked desktop column to keep the marked word visible; the outer page never moves for a word highlight.

Stored assets use the API's current-version manifest. Historical pinned versions do not inherit the latest version's highlight permissions. Unlinking, replacing, closing, buffering, and manual holds clear the active highlight. Each asset owns its ranges, so one asset's cleanup leaves another's highlights intact. The asset should send its current highlight again when valid clock messages resume.

## Ads

The public YouTube API has no dependable ad-state event. Buffering, unavailable clocks, another video, and a duration differing from the expected content duration freeze the last position. **Ad playing? Hold sync** provides an explicit hold for ads indistinguishable through the public API. Resume reads the current content position; it does not add elapsed wall time. This is not a claim to detect every ad automatically.

## Validation

- Unit checks cover the switch and its default hosts, the messages, request validation, pause/backward-seek clocks, buffering, duration mismatches and manual holds.
- `e2e/asset-video.spec.ts` opens a song asset on a host outside the default ones, with the lab off and on; YouTube is stubbed.
- Existing asset and linked-panel tests should remain passing.
- Browser verification used a 234-second video and an asset with 18 source stops, including Tanakh, midrash, Talmud, and long siddur references. Every stop moved the linked reader, with the same player remaining mounted.
- Real playback advanced the source automatically; pausing held its position; seeking selected the expected source. A manual hold stayed at 1:56 while playback continued, then resumed at the current time.
- A real advertisement was not encountered in the local embedded-player test.

Reference: [YouTube IFrame API](https://developers.google.com/youtube/iframe_api_reference).
