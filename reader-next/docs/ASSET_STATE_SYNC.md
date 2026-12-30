# An asset's own state in a room

Atlas **SHL-109**. Builds on the asset panel (SHL-093), the asset protocol (SHL-094), and follow me / rooms
([READER_STATE_API.md](./READER_STATE_API.md), "Follow me" and "Sessions").

People in a room already see the same text: the reader's place travels in each participant's state stream, and followers apply
the stream of the person they follow. An interactive page (a Claude asset) beside that text also has state of its own: its slide,
its scroll, a video's play state and time. This document is the contract that lets an asset share that state, so everyone in the
room sees the same slide and hears the same moment.

## In one paragraph

An asset opts in through the shim (`SefariaLink.shareState`, `onState`, `syncMedia`). The shim sends the asset's state to the
reader over the asset's existing MessagePort. The reader keeps one value per asset in a new **moment slice**, `sefaria.assets`.
From there it travels like the reader's own scroll position:

- in every participant's stream;
- in the room's latest keyframe, which a late joiner receives;
- in a recording.

A follower applies the slice from the stream it follows. The reader then hands the state to the follower's copy of the asset, and
the shim gives it to the page and drives its media with drift correction. **No relay change was needed.** The reader-next room
(`src/lib/session/room.ts`, the Cloudflare relay in `relay/`) and Sefaria Social's room (`packages/session`, `packages/relay`)
carry every moment slice as it is, with no slice allowlist.

## The postMessage contract (asset ↔ reader), version 1

All messages travel on the MessagePort the reader hands the asset in `sefaria:connect` (SHL-094), never on the window.

| Direction      | Message                                                       | When                                                                   |
| -------------- | ------------------------------------------------------------- | ---------------------------------------------------------------------- |
| asset → reader | `{ type: "state", v: 1, state }`                              | the asset's own state changed (the shim: at most 4 a second, trailing) |
| asset → reader | `{ type: "state-subscribe", v: 1 }`                           | the asset wants others' state (once)                                   |
| reader → asset | `{ type: "state", v: 1, state, cause: "follow" \| "replay" }` | the followed person's state, or a recording's; only after subscribe    |

- **Opt-in, both ways.** An asset that never sends `state` shares nothing. An asset that never sends `state-subscribe` is never
  sent anyone's state. Assets built for v1 of the shim are unaffected.
- **Origin.** The frame is `sandbox="allow-scripts"` (an opaque origin), so there is no origin to compare. As with places, the
  reader takes the asset's hello only from its own frame's window (`event.source`), and after that the port itself is the
  capability.
- **Untrusted.** Everything from the asset is checked by `cleanState` (`src/lib/assets/state.ts`):
  - plain JSON only;
  - no `__proto__`, `constructor` or `prototype` key;
  - at most 8 levels deep;
  - at most **4 kB** as JSON text. This is counted while walking the value, before anything else reads it: a message is a structured
    clone, so a few arrays that hold each other twice could otherwise stand for millions of values and freeze the reader.

  The reader's token bucket (10 messages a second per asset, shared with places) drops the excess. The store notifies the stream
  at most every 250 ms, and the last value is never dropped.

- **Size in the room.** The whole slice is at most 6 kB and 8 assets: the most recently changed are kept, the oldest left out.
  This keeps a keyframe well under the room's 16 kB message limit, alongside the reader's own slices.
- **Only what is open.** The slice holds an asset's state only while a panel shows it. One closed before joining a room (perhaps a
  private one) is not told to the room.
- **Which assets.** Samples and stored assets, which every participant can load. A file opened in one tab (`local:`) is never
  shared. The slice is keyed by the panel's asset value (`a<n>=…`), which travels in the address, so the follower has the same
  asset open.

## What the state looks like

The reader treats `state` as opaque JSON. The shim's own shape is:

```js
{
  app?: <whatever the page passed to shareState>,
  media?: { <key>: { playing: boolean, time: number, rate: number, at: number /* the sender's Date.now() */ } }
}
```

## Who wins: the leader/follow rule

The rule for segment following, unchanged:

- **Everyone publishes.** Each participant's reader publishes its own assets' states in its own stream.
- **Followers apply the stream they follow**: the spotlight's, or the person they picked. Within one stream the latest value
  wins, which is last-writer-wins in stream order.
- **Leadership terms.** A spotlight change bumps the term, and followers drop messages from older terms (READER_STATE_API.md,
  "Leadership"). So a lagging message from the previous leader cannot pull an asset back.
- **The applied state becomes the follower's own.** The store records it as this reader's state, so a follower handed the
  spotlight starts from what everyone already sees: the new leader does not jump. An asset's own report within 400 ms of being handed
  a state is ignored, because it was sent before the page saw that state (its opening state, on a late join). Once the reader moves
  the asset on themself, the followed state is forgotten, so it does not come back when the page is opened again.
- **Clicking inside the asset does not break away.** Unlike a scroll in the text, an asset's own clicks don't count as leaving the
  leader, because the frame's input never reaches the reader's window. A follower who changes the slide simply publishes their own
  state, and the next state from the person they follow puts it back. Whether such a click should count as breaking away is an
  open question.

## Media: play, pause, time, and drift

`SefariaLink.syncMedia(el, key, onBlocked?)` shares a `<video>` or `<audio>` element:

- **Sending.** On `play`, `pause`, `seeked`, `ratechange` and `ended`, and every 2 s while playing (so a late joiner's keyframe is
  never more than about 2 s old).
- **Following**, on each state received:
  - `expected = time + (now − at) × rate` while playing (elapsed time capped at 30 s), clamped to the media's duration.
  - More than **1 s** off, or paused: seek to it.
  - **0.15–1 s** off: play 10% faster or slower until caught up (at most 5 s), so the sound does not skip.
  - Under 0.15 s: leave it.
  - Then match play or pause. If the browser refuses to start playback without a gesture, `onBlocked` is called, so the page can
    ask the person to press play (the sample says "press play to join them").
- **Clocks.** `at` is the sender's wall clock, compared with the receiver's. Devices synchronised by NTP are usually within tens
  of milliseconds, which is inside the 0.15 s tolerance. A device whose clock is seconds off will be that far off.
- **Reader-owned YouTube player.** The experiment in [ASSET_VIDEO_EXPERIMENT.md](./ASSET_VIDEO_EXPERIMENT.md) is not synced by
  this change. It belongs to the reader, not the asset, and its sync would go through the same slice. That is a next step: it was
  left out to avoid conflicting with open work on that player.

## Code

| What                                              | Where                                      |
| ------------------------------------------------- | ------------------------------------------ |
| Limits, checks, the slice's value                 | `src/lib/assets/state.ts`                  |
| Messages                                          | `src/lib/assets/protocol.ts`               |
| The shim (reference copy)                         | `src/lib/assets/shim.ts`                   |
| The slice and its store (registered at the root)  | `src/features/assets/asset-state.tsx`      |
| The port's end                                    | `src/features/assets/use-asset-channel.ts` |
| Wiring a panel to the store                       | `src/features/assets/AssetPanel.tsx`       |
| A sample that opts in                             | `public/assets/samples/steps.html`         |
| Two participants in one room, and in two browsers | `e2e/asset-state-sync.spec.ts`             |

## The skill

The MCP skill that teaches Claude to write linked assets (`sefaria-linked-asset`) is not in a repository this change can reach.
`src/lib/assets/shim.ts` names `ai-chatbot server/skills_catalog/skills/sefaria-linked-asset/references/shim.js`, but that path is
not on `ai-chatbot`'s main branch. Until the skill is updated, `src/lib/assets/shim.ts` and this document are the contract, and
assets written from the old skill (shim v1) keep working without sharing state.
