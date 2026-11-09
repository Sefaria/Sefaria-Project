# Reader Experiments: architecture document

2026-12-02 · Akiva Berger

## Overview and design principles

Experiments are a per-user, per-browser layer on top of the new reader (`reader-next/` in `Sefaria/Sefaria-Project`, branch `reader-next`). A Django app holds the catalogue, enrolments, votes and experiment data. A routing cookie sends a browser with an active experiment to the new reader. The new reader loads that experiment's module into fixed slots and draws the experiment bar.

This document is written for the model that will implement it. The product behaviour is in *Reader Experiments: product document*. Where this document and the code disagree, the code is right: say so in the pull request and follow the code.

[embedded figure: experiments architecture · browser, nginx, new reader, Django (node/e43741a8-f045)]

The highlighted box is the only part an experiment's team writes; everything else is built once.

### Principles

1. **Same origin, no separate site.** The session, CSRF and the reader's IndexedDB library cache are bound to the origin, and nginx already routes page requests by cookie. A subdomain would cost all of that and run the same build.
2. **One active experiment per browser.** It keeps the bar, attribution of feedback and conflicts between experiments simple.
3. **The server decides what can be entered.** The client never enables an experiment the catalogue does not list as enterable for this viewer.
4. **Isolated in code and in data.** An experiment lives in its own folder, sees the reader only through a host object, and writes only to its own store.
5. **Off is always safe.** Any failure, pause or kill switch leaves the reader as it was, the rule surfaces already follow.
6. **Reuse what is there.** Labs flags, the reserved `ctx` parameter, the Social opt-in cookie, the surface loader, remote config and the shape of the `social/` Django app are all precedents. Copy their patterns before inventing new ones.

## What exists in reader-next today

Everything below was read from the `reader-next` branch at commit `bcf36ae` (1 December 2026). Paths are relative to the repository root.

| Piece | Where | What it gives this work |
|---|---|---|
| Reader choice | `sefaria/helper/reader_choice.py`, `POST /api/reader-choice`, `reader-next/src/features/shell/reader-choice.ts` | The cookie `reader_version=next` and the profile setting behind it; the audience key `feature.reader.optin.audience` (`staff` by default, or `all`); the kill switch `feature.reader.next.disabled`; "back to classic", which clears the routing cookies and reloads. |
| Page routing | `helm-chart/sefaria/conf/nginx.template.conf.tpl`, map `$reader_page` | In the chart's `optin` mode a page request goes to the new reader when it carries `reader_version=next`, `reader_follow=1` or `reader_social=1`, when the path is `/social` or under it, or when it has a `follow` argument. `/api/` always goes to Django. |
| Labs | `reader-next/src/lib/labs.ts`; `useLab` in `src/features/reader-state/labs.ts` | A fixed list of lab names. A lab is on by remote config `feature.reader.labs.<name>` (a false there is the kill switch), else by this browser's opt-in, else by `PUBLIC_LABS`. Browser opt-ins live in the query cache under `LAB_OPTINS_KEY`. |
| Social opt-in cookie | `reader-next/src/features/shell/social-optin.ts` | The pattern to copy for a routing cookie the client sets: host-only, `path=/`, `samesite=lax`, set and cleared with small pure helpers. |
| Surfaces | `reader-next/contract/surface-host.v1.ts`, `contract/surface-manifest.v1.ts`, `src/lib/surfaces/`, `src/features/surfaces/` | Another app loaded at run time from an allowlisted origin with integrity hashes, handed a `SurfaceHost` (location, navigate, reader state API, workspace commands, viewer, UI language, report). The `Surface` type allows only the id `"social"`. |
| Reserved `ctx` parameter | `reader-next/src/lib/reader/ctx.ts` | A query parameter the reader keeps through its own address rewrites and leaves out of canonical and share links. |
| Remote config | `remote_config/` (`keys.py`, admin, migrations) | Runtime switches edited in Django admin. Keys are declared in `keys.py`; new keys are seeded by a migration. |
| Django app for Social | `social/` | The shape to copy: one app owning its routes, tests and Celery tasks, with browser routes under `/api/social/<name>` on the signed-in session. |
| Page cache headers | `reader-next/src/server/cache-policy.ts` | Every rendered page says `Vary: Cookie`; a signed-in reader's page is `private, no-store`. |
| Enforced rules | `reader-next/test/architecture/rules.ts`, `docs/ARCHITECTURE.md` | Rules such as `ui-boundary`, `writes-through-helper`, `literal-colours`, `url-through-router` and `surface-boundary` fail the unit run when broken. |
| Feature atlas | `reader-next/docs/features/features.json` | Tests and stories carry `// @feature <ID>`. New features need atlas entries. |

### Read before coding

I did not open these, and the design depends on them:

- `reader-next/src/routes/__root.tsx`: where cookies are read, lab opt-ins are stored and the surface is mounted.
- `reader-next/src/features/reader-state/labs.ts`: how `useLab` gets remote config on the client.
- `reader/views.py` `reader_choice_api` and `ReaderChoiceMiddleware`: how Django sets and clears routing cookies.
- `reader-next/docs/DECISIONS.md`, `docs/DEPLOYMENT.md` and `CONTRIBUTING.md`.
- `reader-next/src/lib/analytics/`: the event helper and its naming.

## Experiment registry

An experiment is declared in two places, and it can be entered only when both agree: a catalogue row in Django says what it is and whether it is on, and a module in the reader says what it does.

### Catalogue: a Django model

A new Django app `experiments/`, laid out like `social/`, with a model `Experiment` edited in Django admin, like `RemoteConfigEntry`.

| Field | Type | Meaning |
|---|---|---|
| `slug` | string, unique, `^[a-z][a-z0-9_]{1,31}$` | The experiment's id everywhere: URL, cookie, module folder, data. |
| `title_en`, `title_he` | string | Name on the card and the bar. |
| `pitch_en`, `pitch_he` | string | One line on the card. |
| `description_en`, `description_he` | text | Shown on the confirmation sheet. |
| `data_notice_en`, `data_notice_he` | text | What it stores, shown on the confirmation sheet. Empty when it stores nothing. |
| `image_url` | URL, optional | Screenshot or clip for the card. |
| `owner_name`, `owner_email` | string, email | The team shown on the card, and who receives feedback. |
| `status` | `draft`, `live`, `paused`, `graduated`, `retired` | The lifecycle stage. `live` is enterable by everyone, signed in or not; `draft` by staff only. |
| `requires_signin` | bool | True for anything that saves. |
| `stores_data` | bool | Opens the data API for this experiment. |
| `start_path` | string, optional | A reader address to open on entry when the user is not already on a text. |
| `kind` | `builtin`, `surface` | `surface` is phase 3. |
| `live_at`, `review_at`, `ends_at` | datetime, optional | `live_at` drives the New chip and the Newest order; `ends_at` drives the ending notice and the purge. |

Validation lives on the model (`clean`), so admin and the ORM both refuse a bad row.

### Module: a folder in the reader

Each built-in experiment is a folder `reader-next/src/experiments/<slug>/` with an `index.ts` whose default export is an `ExperimentModule`. `reader-next/src/experiments/registry.ts` maps each slug to a lazy import, so an experiment's code is its own chunk and loads only for a browser that has it active.

[codeBlock {'id': '.6950', 'h': 'f846adf8', 'language': 'ts'}] // reader-next/src/lib/experiments/types.ts
export type Unmount = () => void;

export interface ExperimentModule {
  id: string;      // equals the catalogue slug
  contract: 1;     // the ExperimentHost major it was built for
  slots: {
    /** A full page under /experiments/<slug>/… */
    page?(el: HTMLElement, host: ExperimentHost): Unmount;
    /** A side panel of a text panel, offered in the panel's side menu. */
    sidePanel?: { titleEn: string; titleHe: string; mount(el: HTMLElement, host: ExperimentHost, panelId: string): Unmount };
    /** Survives navigation, beside <main>, like a surface's persistent mount. */
    persistent?(el: HTMLElement, host: ExperimentHost): Unmount;
    /** One button in the reader's toolbar. */
    toolbarButton?: { labelEn: string; labelHe: string; icon: string; onPress(host: ExperimentHost): void };
  };
}

// reader-next/src/experiments/registry.ts
export const EXPERIMENTS: Record<string, () => Promise<{ default: ExperimentModule }>> = {
  sample_reading_time: () => import("./sample_reading_time"),
};

Slots take an element and a host, the same shape as a surface's mounts, so a built-in experiment and a phase 3 surface experiment are handled by one code path. A helper `reactSlot(Component)` in `src/lib/experiments/` wraps a React component as a mount function.

A slug in the catalogue with no module, or a module with no catalogue row, is not enterable. The reader reports the mismatch once through its error reporter.

## Enrolment, activation and the URL

Two separate facts are tracked: which experiment is active in this browser (a cookie), and which experiments this user has ever entered (rows on the server).

### The active experiment: a cookie

`reader_exp=<slug>`, set and cleared by the client with helpers in `reader-next/src/lib/experiments/cookie.ts`, modelled on `social-optin.ts`: host-only, `path=/`, `samesite=lax`, `secure` on https, `max-age` of 30 days, refreshed on each page load while active. One slug only.

Three readers of the cookie:

- **nginx**, to send the page request to the new reader.
- **The reader's server render**, to draw the experiment bar in the first paint with no layout shift.
- **The reader's client**, to load the module.

### The try-link: a reserved query parameter

`exp=<slug>` on any reader address, for example `/Genesis.1?exp=sample_reading_time`.

| Situation | What the reader does |
|---|---|
| `exp` equals the active cookie | Removes `exp` from the address with a router replace. |
| `exp` names an experiment this viewer can enter | Shows the confirmation sheet. **Start** sets the cookie, records the enrolment when signed in, and removes `exp`. **Cancel** removes `exp`. |
| `exp` names an experiment that needs sign-in and the viewer is signed out | Shows the sheet with a sign-in button that returns to the same address, `exp` included. |
| `exp` is malformed, unknown, or not enterable | Removes `exp` and shows a short notice. |

A link never activates an experiment without the sheet, so a shared link cannot change someone's reader silently.

`exp` is handled like `ctx`: kept through the reader's own address rewrites until it is resolved, and left out of `rel=canonical`, `og:url`, the reader state snapshot's `url` and share links. Generalise `src/lib/reader/ctx.ts` into a small list of reserved parameters instead of copying it.

### Why not a separate URL

| Option | Verdict | Reason |
|---|---|---|
| Query parameter and cookie, same origin | Chosen | Addresses stay in Sefaria's grammar, links are shareable, and nginx already routes by cookie. |
| Path prefix such as `/x/<slug>/Genesis.1` | Rejected | Breaks "the URL is the reader state" and every link builder in the reader. |
| Subdomain such as `experiments.sefaria.org` | Rejected | A new origin: cold library cache, cookie-domain and CSRF trusted-origin changes, a new ingress and certificate, for the same build. |

### Routing changes (helm chart)

In `nginx.template.conf.tpl`, extend the `$reader_page` map so a page request goes to the new reader when any of these holds:

- the cookie `reader_exp` is not empty;
- the path is `/experiments` or under it;
- the request has a non-empty `exp` argument.

The map's key is a `|`-joined string and its regexes count fields, so adding a field changes every existing pattern. Change it together with `reader-next/e2e/routing-server.spec.ts` and `routing-pass-through.spec.ts`, and keep the existing cases passing. Also add `/experiments` to whatever list tells the reader which paths are its own (`src/lib/routing/django-paths.ts`, `src/server/route-manifest.ts`).

### Who may enter: one function on the server

`experiments/access.py` `may_enter(user, experiment) -> (bool, reason)`. In order:

1. `reader_choice.next_disabled()` is true: no (`reader_off`).
2. Remote config `feature.reader.experiments.disabled` is true: no (`experiments_off`).
3. Status is not `live`, and not (`draft` with a staff user): no (`not_live`).
4. `requires_signin` and the user is signed out: no (`signin`).
5. Otherwise yes.

There is no audience check. Experiments are open to everyone, and they do not consult `reader_choice.in_audience`: like a Social link, an active experiment brings any visitor to the new reader for as long as it is active. It does not change the reader choice stored on their profile, and `ReaderChoiceMiddleware` must leave `reader_exp` alone, as it leaves `reader_social`.

The client shows what the catalogue endpoint returns (`can_enter`, `reason`) and never repeats this logic.

### Enrolment

When a signed-in user starts an experiment the client posts to `/api/experiments/<slug>/enter`. The server runs `may_enter` again and upserts the enrolment row. A signed-out visitor has only the cookie.

### Exit and the other routing cookies

Exit clears `reader_exp`, posts the exit when signed in, and reloads the same address without `exp`. nginx then sends the request to whichever reader the user normally has.

In `reader-choice.ts`, add `reader_exp` to the cookies that `applyKillSwitch` and `backToClassic` clear, beside `reader_follow` and `reader_social`. Otherwise a user who goes back to classic during an experiment is routed straight back to the new reader.

## Frontend: shell, bar and slots

The reader's root owns the experiment: it reads the cookie, draws the bar, and mounts the active module's slots. An experiment's own code never touches the root.

### New code, by layer

| Path under `reader-next/` | Holds |
|---|---|
| `src/lib/experiments/` | Pure logic and adapters: `cookie.ts`, `param.ts`, `types.ts`, `catalogue.ts` (query options and the adapter from the API shape), `host.ts` (builds the `ExperimentHost`), `data.ts` (the data store client), `react-slot.ts`. |
| `src/features/experiments/` | Composition: `ExperimentProvider`, `ExperimentBarContainer`, `ConfirmSheet`, `ExitPrompt`, `FeedbackForm`, `ExperimentsPage`, `ExperimentSlot` (mount, error boundary, unmount). |
| `src/ui/ExperimentBar/`, `src/ui/ExperimentCard/`, `src/ui/Leaderboard/` | Presentational components with Storybook stories. Props only, per the `ui-boundary` rule. |
| `src/experiments/<slug>/`, `src/experiments/registry.ts` | The experiments themselves. |
| `src/routes/experiments.index.tsx`, `src/routes/experiments.$slug.$.tsx` | The Experiments page, and the page mount for an experiment's own `page` slot. |

### Root wiring

In `src/routes/__root.tsx`, beside where the lab opt-ins are stored:

1. Read `reader_exp` from the request's cookies on the server and from `document.cookie` on the client. Validate the slug against the regex.
2. Put the active slug in the query cache under a key such as `["active-experiment"]`, the pattern `LAB_OPTINS_KEY` uses.
3. When a slug is active, set `data-experiment="<slug>"` on `<html>` and render `ExperimentBarContainer` above `<main>`. The bar is server-rendered from the cookie alone, with the title filled in from the catalogue when it arrives.
4. On the client, fetch the catalogue, confirm the active slug is still enterable, then import the module from the registry and hand its slots to `ExperimentSlot`. Slots render in the browser only, as the surface does.
5. Resolve an `exp` parameter as the table in the previous section says.

A browser with no `reader_exp` cookie and no `exp` parameter downloads none of this: the bar, sheet and slot code are lazy chunks.

### The host object

`ExperimentHost` is what a slot receives. It is the `SurfaceHost` an experiment needs, plus a data store and its own controls:

[codeBlock {'id': '.14894', 'h': '2725d73b', 'language': 'ts'}] export interface ExperimentHost {
  contract: { major: 1; minor: number };
  experiment: { id: string; exit(): void; openFeedback(): void };
  location: SurfaceHost["location"];
  navigate: SurfaceHost["navigate"];
  href: SurfaceHost["href"];
  reader: SurfaceHost["reader"];          // reader state API, workspace commands, ctx
  viewer: Pick<SurfaceHost["viewer"], "get" | "subscribe" | "requestSignIn">;
  ui: SurfaceHost["ui"];
  /** Per-user store for this experiment. Rejects when signed out or when the experiment does not store data. */
  data: {
    get(key: string): Promise<unknown | undefined>;
    set(key: string, value: unknown): Promise<void>;
    delete(key: string): Promise<void>;
    list(): Promise<string[]>;
  };
  report: SurfaceHost["report"];
}

Build it in `src/lib/experiments/host.ts` from the same pieces `src/lib/surfaces/host.ts` uses. A built-in experiment gets no identity token. Reads of library content go through the reader's existing cache and API layer.

### The experiment bar

- A labelled region with the experiment's title, **Feedback** and **Exit**. Exit is a real button, reachable by keyboard, first in the bar's tab order.
- Colours come from the Labs palette already in `src/ui/tokens/tokens.css` with light and dark values (the `literal-colours` rule).
- Fixed height from a token, reserved in the layout on the server render, so nothing shifts on hydration.
- At phone width it becomes a pill after the first scroll and expands on tap.
- Not shown on the standalone pages that hide the site header.
- An ending notice replaces the pitch line when `ends_at` is within 14 days.

### The Experiments page and leaderboard

The page uses components and tokens the reader already has (`src/ui`, `src/ui/tokens/tokens.css`). Open each component's story for its variants before using it; add a variant in preference to a new component.

| Element | Build from | Tokens |
|---|---|---|
| Page | `src/routes/experiments.index.tsx`; one column, `max-width: var(--sefaria-reader-measure)` | `--sefaria-color-page`; heading at `--sefaria-text-sans-h2` |
| Sort control | `SegmentedControl`, three options | its own |
| Row | New `ExperimentCard`, each an `<li>` in an `<ol>` | `--sefaria-color-surface`, 1px `--sefaria-color-border`, `--sefaria-radius-lg`, `--sefaria-shadow-card`, padding `--sefaria-space-4`, `--sefaria-space-3` between rows |
| Rank | Text | `--sefaria-font-text-en`, `--sefaria-text-serif-h3`, `--sefaria-color-text-secondary` |
| Name, pitch, stats | `InterfaceText` | Name at `--sefaria-text-sans-body`, weight 600; pitch at `--sefaria-text-sans-small` in `--sefaria-color-text-secondary`; stats at `--sefaria-text-caption` in `--sefaria-color-text-dark-grey` |
| New chip | Text in a pill | `--sefaria-color-chip`, `--sefaria-color-text-on-chip`, `--sefaria-radius-pill`, `--sefaria-text-micro` |
| Vote | `Button` as a toggle with `aria-pressed` and a label that includes the count | Pressed: `--sefaria-color-highlight` with `--sefaria-color-brand`; focus ring `--sefaria-color-focus` |
| Try, Exit | `Button`, primary | `--sefaria-color-brand`, `--sefaria-color-on-brand` |
| Loading | `Skeleton` rows | its own |
| Sign-up prompt on Vote | `SignUpModal` | its own |
| Confirmation sheet, exit prompt | `Modal` | its own |
| Feedback form | Check `Feedback` and `FeedbackView` first | their own |
| Experiment bar | New `ExperimentBar` | `--sefaria-labs-night` background, `--sefaria-labs-night-ink` text, `--sefaria-labs-live-bright` for the flask icon and the rule under the bar |

Behaviour:

- A vote is a plain request followed by invalidating the catalogue query, the reader's rule for writes. The button is disabled while the request is pending; there is no optimistic count.
- The chosen tab is kept in the URL as `?sort=loved` or `?sort=newest`, through the router, so a sorted view can be shared and Back works.
- Below the phone breakpoint a row stacks: rank and name, pitch, stats, then Vote and Try at full width with touch targets of at least 44px.
- Counts are formatted for the interface language. Every element that sets `lang` sets `dir`.
- With fewer than three live experiments the rank numerals are left out.

### Isolation

- Each slot renders inside an error boundary. An error unmounts that slot, is reported with the slug, and the bar shows "Something went wrong in this experiment" with Exit.
- A new architecture rule, `experiment-boundary`, in `test/architecture/rules.ts`: files under `src/experiments/**` import only from their own folder, `src/ui`, and `src/lib/experiments/types.ts` and `react-slot.ts`. Only `src/features/experiments` and `src/lib/experiments` import `src/experiments/registry.ts`.
- Every write goes through `src/lib/auth/http.ts` (the `writes-through-helper` rule), which the data store client does on the experiment's behalf.

### Surface experiments (phase 3)

An experiment with `kind: surface` is released from another repository and loaded by `src/lib/surfaces/load.ts`. That needs the `Surface` id to stop being the literal `"social"`, and the origin allowlist to be per experiment instead of `PUBLIC_SOCIAL_ORIGINS`. Both change a published contract, so design them as their own piece of work with the Social team before phase 3 starts.

## Data: tagged collections

Experiments write to production, into collections of their own where every document carries the experiment's slug and the user's id. This is the approach proposed in November: no second database to migrate from, records that can be promoted when a feature graduates, and records that can be deleted when it does not.

### Collections

The catalogue is the SQL model above. Everything else is MongoDB, in the `experiments/` app. The limits are proposals; put them in settings.

| Collection | Document | Unique on | Notes |
|---|---|---|---|
| `experiment_enrollments` | `uid`, `slug`, `first_entered`, `last_entered`, `days_entered` (list of dates), `exits` | `uid`, `slug` | `days_entered` feeds "came back". |
| `experiment_votes` | `uid`, `slug`, `created` | `uid`, `slug` | Requires an enrolment. |
| `experiment_feedback` | `slug`, `uid` or null, `rating` (1, -1 or null), `text` (up to 2,000 characters), `path`, `created` | none | `rating` is set by the exit prompt. |
| `experiment_data` | `slug`, `uid`, `key`, `value` (JSON), `updated` | `slug`, `uid`, `key` | Up to 64 KB per value and 200 keys per user per experiment. |
| `experiment_stats` | `slug`, `tried`, `came_back`, `votes`, `up`, `down`, `computed_at` | `slug` | Written hourly by a Celery task. Also holds votes_14d, tried_14d and loved, defined under Leaderboard. |

Create the indexes where the project creates its other Mongo indexes.

### Rules

- An experiment's only write path is `/api/experiments/<slug>/data/<key>`. It has no access to sheets, notes, saved texts, history or profile writes. Reading goes through the public API like any reader feature.
- The server accepts a data write only when the experiment is `live` (or `draft` for staff), has `stores_data`, and the user is enrolled.
- Data is per user. Data shared between users, such as public annotations, is out of scope and needs its own design for moderation and visibility.
- Derived data a team builds offline, such as embeddings or predictions, lives in that team's own service. The experiment's module calls it; this system does not host it.

### Ending an experiment

- **Retired.** A management command `purge_experiment <slug>` deletes the experiment's rows in all five collections. A daily Celery task runs it for every retired experiment whose `ends_at` is more than 30 days past.
- **Graduated.** A management command `export_experiment_data <slug>` writes the `experiment_data` rows as JSON Lines for the migration script of the feature that replaces it. The purge then runs as for a retired experiment.
- **Account deletion.** Deleting an account deletes that user's rows in all the experiment collections. Hook into the path that already fires the `user.deleted` webhook (`social/user_deleted.py` shows where).

## APIs, events and the leaderboard

All routes are served by the `experiments/` Django app under `/api/experiments`, on the signed-in session with CSRF, the first shape in `social/README.md`. nginx sends `/api/` to Django whatever the cookies say.

### Routes

| Method and route | Who | What it does |
|---|---|---|
| `GET /api/experiments` | Anyone | The experiments this viewer may see. Per item: the catalogue fields in both languages, `can_enter`, `reason`, `enrolled`, `voted`, and `stats` (`votes`, `tried`, `came_back`). Staff also get drafts, and `up` and `down`. Ordered by trending. The stats also carry votes_14d, tried_14d and loved, beside `came_back`. |
| `POST /api/experiments/<slug>/enter` | Signed in | Runs `may_enter`; upserts the enrolment; adds today to `days_entered`. Returns 403 with the reason when refused. |
| `POST /api/experiments/<slug>/exit` | Signed in | Counts the exit. Optional body: `rating`, `text`, stored as feedback. |
| `POST /api/experiments/<slug>/vote`, `DELETE` the same | Signed in and enrolled | Adds or removes the user's vote. Idempotent. |
| `POST /api/experiments/<slug>/feedback` | Anyone | Stores a comment with the path it was sent from. Rate-limited per session and per address. |
| `GET /api/experiments/<slug>/data` | Signed in and enrolled | The user's keys for this experiment. |
| `GET`, `PUT`, `DELETE /api/experiments/<slug>/data/<key>` | Signed in and enrolled | One value. `PUT` enforces the size and key limits. Keys match `^[A-Za-z0-9_.-]{1,64}$`. |

Responses are JSON. Errors use the error shape the project's other `/api/` routes use. The catalogue response is `private` for a signed-in viewer and cacheable for a minute for a signed-out one.

### Remote config keys

Add to `remote_config/keys.py` and seed with a migration, as `0003_reader_optin_audience.py` does:

| Key | Type | Default | Meaning |
|---|---|---|---|
| `feature.reader.experiments.disabled` | bool | false | The global kill switch. True makes `may_enter` refuse everything and the client eject everyone. |

### Leaderboard

A Celery task `experiments.compute_stats` runs hourly and rewrites `experiment_stats` for every `live` experiment.

| Field | How it is computed |
|---|---|
| `tried` | Enrolments for the slug. |
| `came_back` | Enrolments with two or more entries in `days_entered`. |
| `votes` | Rows in `experiment_votes`. |
| `votes_14d` | Votes created in the last 14 days. |
| `tried_14d` | Enrolments with an entry in `days_entered` in the last 14 days. |
| `loved` | The lower bound below, or null when `tried` is under 20. |
| `up`, `down` | Feedback rows with rating 1 and -1. Staff only. |

`loved` is the Wilson lower bound of the share of people who tried the experiment and voted for it, with p = votes / tried, n = tried and z = 1.96:

[codeBlock {'id': '.34070', 'h': '456730f3', 'language': 'latex'}] \frac{p + \frac{z^2}{2n} - z\sqrt{\frac{p(1-p)}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}

The three orders:

- **Trending** (default): `votes_14d` descending, then `tried_14d`, then `live_at`.
- **Most loved**: `loved` descending, nulls last in `live_at` order.
- **Newest**: `live_at` descending.

`GET /api/experiments` reads `experiment_stats` and never counts live. It returns the list in trending order with every field, and the client re-sorts for the other two tabs, since the list is short. The server returns null for any public count below 10, so small numbers are hidden at the source and not only in the page. An experiment is `new` while `live_at` is within 14 days.

### Analytics events

Send through the reader's analytics layer (`src/lib/analytics/`), named to its convention:

| Event | Properties |
|---|---|
| Catalogue viewed | none |
| Confirmation shown | `slug`, `via` (`page` or `link`) |
| Experiment entered | `slug`, `via`, `signed_in` |
| Experiment exited | `slug`, `seconds_active`, `via` (`bar`, `switch`, `paused`, `kill`) |
| Feedback sent | `slug`, `has_rating` |
| Vote changed | `slug`, `voted` |
| Experiment error | `slug`, `slot` |

While an experiment is active, every other analytics event the reader sends carries the slug as a dimension, so an experiment's effect on ordinary reading can be measured.

## Safety

Three switches turn experiments off without a deploy, and every failure path ends in the ordinary reader.

### Kill switches

| Level | Switch | Effect |
|---|---|---|
| One experiment | `status` set to `paused` in Django admin | `may_enter` refuses it. Clients inside it are ejected. |
| All experiments | Remote config `feature.reader.experiments.disabled` true | The same, for every experiment. The Experiments page says experiments are unavailable. |
| The new reader | Remote config `feature.reader.next.disabled` true (exists) | Nobody is sent to the new reader. `reader_exp` is cleared with the other routing cookies. |

**Ejection.** While an experiment is active the client refetches the catalogue every 60 seconds and when the tab regains focus. If the active slug is no longer enterable it unmounts the slots, clears the cookie, shows "This experiment has ended" and reloads without `exp`. Guard the reload the way `applyKillSwitch` does, at most once per interval per session, so a misconfiguration cannot loop.

**Propagation.** `remote_config/README.md` says its cache is local to each process. Check how the existing reader kill switch reaches every pod and use the same path. Read the `Experiment` model through a cache of 30 seconds or less so a pause does not depend on a process reload.

### Security and privacy

- The slug is checked against its regex on the server, in the cookie reader and in the parameter reader. It selects a module only by lookup in the registry object, never by building an import path.
- All write routes require the session and CSRF. Data writes are size-limited and rate-limited. Feedback text is stored as text and escaped wherever it is shown.
- A built-in experiment gets no identity token and no route to core writes.
- The confirmation sheet shows the experiment's data notice before entry. Account deletion removes the user's experiment rows.
- `reader_exp` is a routing cookie, not access. Holding it grants nothing the server would refuse.

### Performance

- A browser with no active experiment makes no extra request and downloads no experiment code. Confirm against `scripts/budgets/baseline.json`.
- A browser with one makes one catalogue request, cached in memory, and loads one module chunk.
- Reader pages already vary on the cookie, so a signed-out page with `reader_exp` is cached apart from the page without it.

### Tests

| Level | What to cover |
|---|---|
| Unit (Vitest) | Cookie and parameter helpers; the reserved-parameter handling in canonical and share links; the catalogue adapter; the host's data client; the reload guard. |
| Component (Storybook) | The bar (desktop, phone pill, Hebrew, ending notice, error state), the card, the leaderboard, the confirmation sheet. |
| Architecture | The `experiment-boundary` rule, with an empty baseline. |
| Django | The `may_enter` matrix (status, staff or not, signed in or not, each kill switch); vote uniqueness and the enrolment requirement; data limits; purge, export and account deletion; the stats task. |
| End to end (Playwright) | `e2e/experiments.spec.ts` with a fixture experiment under `e2e/fixtures/`: enter from the page and by link; the bar persists across navigation and reload; exit returns to the same text; a pause ejects; a declined sheet leaves the reader unchanged; phone and Hebrew. Extend the routing specs for the nginx changes. |

Add atlas entries for the new features to `docs/features/features.json` and tag the tests with their IDs.

## Build plan

Build in four phases on branches off `reader-next`, each a reviewable set of pull requests that leaves the reader shippable. Phase 0 is the one to start now.

### Phase 0: foundation, on a draft experiment

In this order:

1. Read the files listed under "Read before coding" and note anything that contradicts this document.
2. Django: the `experiments/` app with the `Experiment` model, admin, migration, `access.may_enter`, `GET /api/experiments`, and the remote config kill-switch key with its migration. Tests for the `may_enter` matrix.
3. Helm: the three additions to `$reader_page`, with the routing specs.
4. Reader `src/lib/experiments/`: cookie, parameter, types, catalogue adapter, with unit tests. Generalise the reserved-parameter handling from `ctx.ts`.
5. Reader `src/ui/ExperimentBar` with stories, then the root wiring: cookie read, `data-experiment`, the bar, exit.
6. The registry, `ExperimentSlot` with its error boundary, a first `ExperimentHost` without `data`, and the `experiment-boundary` rule.
7. The sample experiment `sample_reading_time`: a side panel that shows an estimated reading time for the open section. Read-only, no data, enough to prove a slot, the host and the lazy chunk.
8. Entry by `?exp=` with a minimal confirmation sheet; ejection on pause; `reader_exp` added to the kill-switch and back-to-classic cookie clearing.
9. `e2e/experiments.spec.ts` and the atlas entries.

**Accepted when:** on staging, a staff user opens `/Genesis.1?exp=sample_reading_time`, confirms, sees the bar on every page through navigation and reload, and exits to the same text. Pausing the experiment in admin ejects them within 60 seconds. While the experiment is a draft, a non-staff user following the same link is told it is unavailable; once it is set live, a signed-out visitor who normally gets the classic reader can enter it and exits back to the classic reader. A classic-reader user who never touches a link sees no change, and the bundle budgets hold.

### Phase 1: public page

The `/experiments` route with cards from the catalogue; the full confirmation sheet with the data notice; `enter` and `exit` routes and the enrolments collection; the feedback route and form; the exit prompt; links from the account menu and account settings, and a link to the page from the classic reader; signed-out entry to read-only experiments; analytics events; Hebrew strings in `src/lib/i18n`; phone layout.

**Accepted when:** any visitor, signed in or not, on either reader, completes find, enter, feedback and exit on desktop and phone in both languages, and each step appears in analytics.

### Phase 2: leaderboard and saving

Votes; the stats task; the leaderboard rows with their three orders, the New chip and the hidden small counts; the data routes, limits and `host.data`; the ending notice on the bar; `purge_experiment`, `export_experiment_data`, the daily purge task and the account-deletion hook. A second sample experiment that saves one value.

**Accepted when:** the displayed counts match the collections after the task runs; a saved value survives a reload and another browser; retiring the experiment and running the purge leaves no rows for its slug.

### Phase 3: outside builders

The surface-experiment contract and loader changes, designed first with the Social team; a page for owners showing an experiment's numbers and feedback.

**Accepted when:** an experiment released from another repository runs in the reader with no change to the reader's repository beyond its catalogue row.

### Conventions to follow

- The rules in `reader-next/docs/ARCHITECTURE.md` and `CONTRIBUTING.md`. New violations fail the unit run.
- Every user-facing string in English and Hebrew, every element that sets `lang` sets `dir`.
- New colours as tokens with light and dark values.
- A decision that changes behaviour described here gets an entry in `reader-next/docs/DECISIONS.md`.

## Open questions

These are not settled by this document. The first two should be answered before an experiment is set live for the public.

- **Public traffic on the new reader.** Experiments are open to everyone, so any visitor can reach the new reader by entering one, ahead of its own rollout. Confirm the reader pods are sized for that and that nothing in the new reader assumes a signed-in or staff user.
- **Shared caches.** Is there a cache in front of the reader pods (Varnish or Cloudflare) that keys pages without the cookie? If so, a signed-out page with `reader_exp` could be served to someone without it. Confirm it honours `Vary: Cookie`, or mark pages with an active experiment `private`.
- **Kill switch propagation.** How a remote config change reaches every Django process and the reader's server, and how quickly.
- **nginx map.** The exact regexes for the extended `$reader_page` map are left to the implementer, guarded by the routing specs.
- **Classic reader link.** Which Django template carries the link to `/experiments` for classic-reader users.
- **Text-level slot.** Many experiments will want to decorate segments of text (highlights, inline markers). That slot is left out because it sits on the reader's hottest render path. Design it when the first experiment needs it.
- **Labs and experiments.** Labs flags stay as they are. Whether a lab with a browser opt-in, such as `social`, should later be listed in the catalogue is undecided.
- **Atlas IDs.** Which prefix the new features take in `features.json`.
- **Mongo indexes and Celery beat.** Where the project declares them; follow the existing place.
