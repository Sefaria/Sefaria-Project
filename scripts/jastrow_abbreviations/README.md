# Jastrow abbreviations experiment

Question: how many more Jastrow citations does the linker resolve once Ezra Brand's Jastrow abbreviation
list (bekiut.com/jastrow/abbreviations, MIT license) is added as English titles on NonUniqueTerms?

| Script                       | What it does                                                                  | Writes to the DB?               |
| ---------------------------- | ----------------------------------------------------------------------------- | ------------------------------- |
| `build_term_mapping.py`      | Maps each abbreviation's expansion to a NonUniqueTerm; CSV for review         | No                              |
| `import_term_titles.py`      | Adds the reviewed abbreviations as term titles (dry run by default; `--undo`) | With `--apply`                  |
| `enqueue_jastrow_linking.py` | Queues one real linker job per Jastrow segment (NER + resolution)             | Via the workers, with `--apply` |
| `replay_linker_output.py`    | Exports stored citations, or re-resolves them with NER held constant          | No                              |
| `diff_linker_results.py`     | Before/after transition table and a CSV of changed citations                  | No                              |

## Why a real linker run is needed first

The linker has never run over Jastrow's 32,512 dictionary entries, only over its preface and its two
abbreviation lists (checked on the local DB; check again on the cauldron after the restore with
`db.linker_output.count_documents({"ref": {"$regex": "^Jastrow, "}})`). Jastrow's existing links come
from an old offline parser. So there are no stored citation spans to compare yet. One real run creates
them; after that, before and after are both cheap replays.

Compare replay with replay, never stored output with a replay: code changes since the stored run already
move results (on the local front matter, 23 of 498 citations changed with no titles added).

## Order of operations on a cauldron

Follow the wiki runbooks `runbooks/cauldron-lifecycle.md` and `runbooks/dictionary-to-cauldron-linker-run.md`.

1. Draft PR from this branch so images build (no PR, no images). Wait for the Continuous workflow.
2. `./create-cauldron.sh --name <name> --branch jastrow-ezra-abbrevs --tasks --linker --no-keda`
   (`--linker` for the GPU NER server, `--tasks` for workers, `--no-keda` so it stays awake for Ezra).
3. Wait for the Mongo restore to finish (it drops the DB, so nothing written earlier survives).
4. Baseline run, with the current terms: on the web pod,
   `python enqueue_jastrow_linking.py --apply --limit 5` as a smoke test, then the full run detached with a
   checkpoint. Tune the workers as in the runbook. About 33k segments: roughly 4 to 14 hours.
5. Release the GPU and tasks (runbook Step 6). Everything below runs without them.
6. In a one-off ~8Gi pod (not the web pod, which OOMs):
   - `replay_linker_output.py --mode replay --out before.jsonl`
   - `build_term_mapping.py`, review the CSV by hand (`include`, `slug`), then
     `import_term_titles.py --mapping mapping.csv --apply --uid <id> --log added.json`
   - restart the pod so it reloads terms, then `replay_linker_output.py --mode replay --out after.jsonl`
   - `diff_linker_results.py before.jsonl after.jsonl --changes changes.csv`; read samples of each transition.
7. To show Ezra linked pages, re-link the segments whose citations changed (re-enable tasks and the GPU
   and run `enqueue_jastrow_linking.py --apply --headwords "..."`), then send a page URL, never the root `/`.

## Reviewing the mapping CSV

- Pre-included: single matches to a term used in some book's match templates, with a capitalized
  abbreviation and no other term already holding that title.
- `multiple` rows (e.g. `Bshall.` -> beshalach | vayehi-beshalach) need a slug picked by hand.
- `collision` means another term already has this abbreviation (e.g. `Ab`): adding it can create ambiguity.
- Short abbreviations (`O.`, `Y.`, `Vay.`, `Matt.`) are the riskiest for wrong matches; spot-check them in the diff.
- Section names (Pesikta pisqa names, Sifra sections) resolve only where some book or alt structure uses
  the term in a match template. Neither Pesikta has such a structure yet, so those need new templates first.
