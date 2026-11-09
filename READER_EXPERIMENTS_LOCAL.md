# Reader Experiments: local demo stack

Untracked; do not commit. Branch `reader-experiments-phase-2` (worktree `/Users/akiva/Sefaria/dev/Sefaria-Project/.claude/worktrees/reader-experiments-c8baf2`).

## Address

**http://localhost:3140**: the reader-next server with production-like routing. Django pages and `/api` pass through to Django on
127.0.0.1:8000; the new reader serves `/experiments`, texts, `?exp=` and `reader_exp`.

## Logins (local throwaway accounts)

| Role | Email | Password |
|---|---|---|
| Staff (and superuser) | staff1@example.com | `lgV2Pce7fc29sh4L` |
| Ordinary reader | user1@example.com | `9vDxKXxRzWL20pB7` |

Sign in at http://localhost:3140/login. Use a private window for the second account, or sign out in between.

## Click path

1. **Signed out, try-link:** open http://localhost:3140/Genesis.1?exp=sample_reading_time. The confirmation sheet appears; click
   **Start**. The Reading time panel and the experiment bar (Feedback, Exit) appear above the text.
2. **The leaderboard:** http://localhost:3140/experiments.
   - Reading time ranks 1 and Mark my place ranks 2. Both show "Tried by" counts, a "% came back" share and votes.
   - **Margin notes (demo row)** carries a New chip and no counts, because it has fewer than 10 readers.
   - The Trending, Most loved and Newest tabs re-sort the list.
3. **Vote:** signed out, Vote sends you to sign-up or sign-in and casts the vote when you come back (`?vote=`). Signed in as
   user1, cards you have not tried say "Try it to vote". Try one, come back, vote, then withdraw the vote.
4. **Feedback:** in an experiment, open the bar's **Feedback**, give a thumbs up or down plus a comment, and send.
5. **Exit:** the bar's **Exit** offers an optional rating, then returns the reader to normal.
6. **Staff view:** signed in as staff1, /experiments also shows **Draft idea (staff only)**, a "Staff: N up, M down" line on each
   card, and staff thumbs. As user1 or signed out, the draft is absent and its API answers 404.
7. **Pause and watch the ejection:**
   - In one window, be inside Reading time (step 1).
   - In admin, open http://localhost:3140/admin/experiments/experiment/, then **sample_reading_time**, set Status to **Paused** and
     save.
   - Within about 15 seconds (the server's live cache), the next navigation or refresh in the reader drops you out of the
     experiment with a notice.
   - Set it back to **Live** afterwards.
8. **Admin:** http://localhost:3140/admin/experiments/experiment/ (staff1).
9. **Recompute the numbers** after clicking around: run the command under "Commands" below.

## What is running

| What | Where | Log / pid |
|---|---|---|
| Docker `expman-mongo` (mongo:4.4) | 127.0.0.1:27017 | `docker logs expman-mongo` |
| Docker `expman-redis` (redis:7) | 127.0.0.1:6379 | |
| Docker `expman-pg` (postgres:16, db `expman`) | 127.0.0.1:54329 | |
| Django runserver (settings `expman_settings`) | 127.0.0.1:8000 | `/Users/akiva/Sefaria/dev/reader-experiments-local/django.log`, `django.pid` |
| reader-next dev server (Vite, pass-through on) | localhost:3140 | `/Users/akiva/Sefaria/dev/reader-experiments-local/reader.log`, `reader.pid` |

The containers use `--rm`, so stopping them deletes all the data. The Docker project containers `sefaria-project-db-1` and
`sefaria-project-cache-1` are your own Mongo and Redis; they are stopped, and they use the same ports. Do not start them while this
stack is up.

## Stop it

```bash
kill $(cat /Users/akiva/Sefaria/dev/reader-experiments-local/django.pid) $(cat /Users/akiva/Sefaria/dev/reader-experiments-local/reader.pid)
```

```bash
docker stop expman-mongo expman-redis expman-pg
```

If the reader's pid is stale (npm starts a child process): `lsof -ti tcp:3140 | xargs kill`.

## Commands (from the worktree root)

```bash
cd /Users/akiva/Sefaria/dev/Sefaria-Project/.claude/worktrees/reader-experiments-c8baf2 && PYTHONPATH=/Users/akiva/Sefaria/dev/reader-experiments-local:. DJANGO_SETTINGS_MODULE=expman_settings /private/tmp/claude-501/-Users-akiva-Sefaria-dev-Sefaria-Project--claude-worktrees-reader-experiments-c8baf2/aa3594b2-ddd7-4ea2-bea7-9591b27cf5fa/scratchpad/venv312/bin/python manage.py compute_experiment_stats
```

## What is fake

- **Accounts:** the two accounts above are local placeholders (example.com).
- **Readers behind the numbers:**
  - Every count comes from made-up readers with uids 900000 and up. They have no accounts.
  - Their enrolments, votes and thumbs were written by `/Users/akiva/Sefaria/dev/reader-experiments-local/seed_local.py`. The feedback comments start "Made-up".
- **The two sample experiments:** live in this local database only. Their migrations leave them as drafts.
- **local_margin_notes:** a catalogue row with no module behind it. Its try-link opens the reader with nothing new, because the client
  ignores slugs it has no module for. It exists to show the New chip, hidden counts and the third rank (rank numerals need 3 live
  experiments).
- **local_draft_idea:** a staff-only draft with no module.
- **Texts:**
  - The Mongo data is the repo's pytest fixture set. Its texts are empty stubs.
  - Genesis 1–2, Exodus 20 and Psalms 23 (Hebrew Masoretic plus JPS gender-sensitive English) were copied in from the public Sefaria
    API, and their version state was rebuilt (`/Users/akiva/Sefaria/dev/reader-experiments-local/fill_texts.py`).
  - Other chapters open empty or fail.
  - Stub versions had `direction` and `languageFamilyName` filled in locally.
- **Admin path:** the local settings move the admin to `/admin` (`/Users/akiva/Sefaria/dev/reader-experiments-local/expman_settings.py`) so it routes the way production does.
  The worktree's `local_settings.py` uses another path, which loops on the trailing slash through the reader's server.
- **Scratch location:** the Python virtualenv lives in a scratch directory (`/private/tmp/claude-501/-Users-akiva-Sefaria-dev-Sefaria-Project--claude-worktrees-reader-experiments-c8baf2/aa3594b2-ddd7-4ea2-bea7-9591b27cf5fa/scratchpad/venv312`) that a reboot or cleanup can remove.
