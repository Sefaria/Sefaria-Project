# Reader-next asset video experiment

An interactive asset can request a host-owned YouTube player above its sandboxed annotation frame. The host sends playback position through a separate private MessagePort. The existing SefariaLink protocol still moves the linked text panel.

This experiment is enabled only on localhost, 127.0.0.1 and the two reader-next.cauldron.sefaria.org hostnames. It does not enable video on the main reader. The asset frame keeps its existing CSP, opaque origin and sandbox attributes.

## Connection

The asset posts to its parent:

```js
{type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: "abcdefghijk", duration: 234}
```

The reader accepts this only from its own asset iframe, validates the request, and returns `sefaria:media-connect` with a MessagePort. The viewer then clicks **Load YouTube video**. Only the official YouTube iframe API and the validated 11-character video ID are used. Arbitrary script and frame URLs are not accepted.

The port sends `{type: "clock", v: 1, videoId, time, state}` four times per second. States are `playing`, `paused`, `waiting`, `held`, `ended`, and `error`. Position always comes from the player; there is no wall-clock extrapolation. The asset can request `{type: "seek", seconds}` within the declared duration. Requests are rate-limited and ignored during a manual hold.

The player is a sibling of the asset frame, and remains mounted while references change. Closing or replacing the asset destroys the player and closes its port.

## Ads

The public YouTube API has no dependable ad-state event. Buffering, unavailable clocks, another video, and a duration differing from the expected content duration freeze the last position. **Ad playing? Hold sync** provides an explicit hold for ads indistinguishable through the public API. Resume reads the current content position; it does not add elapsed wall time. This is not a claim to detect every ad automatically.

## Validation

- Unit checks cover the hostname boundary, request validation, pause/backward-seek clocks, buffering, duration mismatches and manual holds.
- Existing asset and linked-panel tests should remain passing.
- Browser verification used a 234-second video and an asset with 18 source stops, including Tanakh, midrash, Talmud, and long siddur references. Every stop moved the linked reader, with the same player remaining mounted.
- Real playback advanced the source automatically; pausing held its position; seeking selected the expected source. A manual hold stayed at 1:56 while playback continued, then resumed at the current time.
- A real advertisement was not encountered in the local embedded-player test.

Reference: [YouTube IFrame API](https://developers.google.com/youtube/iframe_api_reference).
