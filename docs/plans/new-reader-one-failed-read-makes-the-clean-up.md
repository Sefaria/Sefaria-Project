<!-- prettier-ignore-start -->

# New Reader: a failed read of the disk cache's index no longer deletes every stored text

The plan as it was approved: its goal, decisions, checks, steps and scope. Code wrote this file, and an edit here changes nothing. A change of the plan needs an addition and a person's yes.

## Goal

When the clean-up of the texts kept on the device cannot read its own index, it deletes nothing, reports nothing removed and tries again the next time it runs. When it can read the index, it works exactly as today.

reader-next/src/lib/cache/storage.ts:181 turns a failed read of the metadata index into an empty list. Line 182 then deletes every stored entry that the list does not name, which is all of them.

## Who said yes

- The plan, version 3, approved by yotam on 2026-12-29 20:56 UTC. Hash: `672bf3171869d2894735dba79535e31dd43da323ac3d8e7edc846ac59495fac1`

## Decisions

- D1 What does the clean-up do when it cannot read its index? **a, Delete nothing, warn once per visit in the console** (answered by yotam on 2026-12-29)
  - The story asks that nothing is deleted and that it tries again later. It does not say whether the skipped clean-up leaves a trace. A failed disk write already warns once in the console (storage.ts:128-131).
  - If the index can never be read on some device, the clean-up never runs there and stored texts grow until the browser's limit. Without a trace nobody would know why.
  - a, Delete nothing, warn once per visit in the console; gain: A lasting failure can be seen, in the way the same file already reports a failed write.; cost: One flag and one message more than the story asks for.; this was suggested
  - b, Delete nothing, say nothing; gain: The smallest change: take out only the .catch on line 181. sweepDisk then rejects before any deletion, and sweepOnce (line 231), which every caller in the app uses, already turns that into 0 removed.; cost: A lasting failure stays invisible. V7 goes out, and the test calls sweepOnce, because sweepDisk itself rejects.
  - c, Read the index a second time at once; if that fails too, do as in a; gain: A passing fault costs no clean-up.; cost: More code and tests, for a fault that was never seen in practice.

## How we know that it works

- V1 A reader's stored texts stay on the device after one failed read of the index, so pages they opened before still open from the disk.
  - Checked: `unit-targets`, `e2e-desktop`, `reader-next/src/lib/cache/storage-sweep.test.ts`
  - One sees: Unit: after a clean-up whose index read failed, the stored text is still there and the cache's own getItem returns it. Journey: reader-next/e2e/freshness.spec.ts still opens a section read less than an hour ago with no request.
  - Passes when: The new test fails on the old code and passes on the new code. The desktop journeys pass in CI on the pull request.
  - If not: If the unit test fails, the clean-up does not stop before its first deletion. If the journey fails, the change reached the path where the index can be read: narrow it to the failed read.
- V2 When the index can't be read, the clean-up removes nothing and reports nothing removed.
  - Checked: `unit-targets`, `reader-next/src/lib/cache/storage-sweep.test.ts`
  - One sees: sweepDisk resolves to { removed: 0, keptBytes: 0 } when the read inside the index database fails, and the list of stored keys is the same before and after. The same holds when opening that database throws; today that case deletes nothing either, but sweepDisk rejects.
  - Passes when: Both failure cases pass.
  - If not: The failed read must return before the unknown-entry, expiry and size steps.
- V3 When the index can be read, entries it does not know are still removed, and expiry and the size limit work as before.
  - Checked: `unit-targets`, `unit`, `reader-next/src/lib/cache/storage-sweep.test.ts`
  - One sees: The four tests under 'the disk cache is bounded' in storage.test.ts pass and that file is not changed. In the new test, the first clean-up that can read the index again removes the unknown entry and keeps the known one.
  - Passes when: The whole unit suite passes with storage.test.ts unchanged, and so does the new file.
  - If not: Put the code after the index read back to what it is on the base branch.
- V4 A test covers a failed read and an unknown entry.
  - Checked: `unit-targets`, `reader-next/src/lib/cache/storage-sweep.test.ts`
  - One sees: storage-sweep.test.ts stores one entry that the index knows and one that it does not, makes the index read fail, and checks both entries after each clean-up.
  - Passes when: The file has this test and it runs.
  - If not: Make the index database's read fail, not the value store's.
- V5 The type check passes.
  - Checked: `types`
  - One sees: The type check of reader-next ends without an error.
  - Passes when: No TypeScript error.
  - If not: Correct the reported line in storage.ts or in the new test.
- V6 What is stored, for how long, the size limit, and the removal of stored copies after an edit are unchanged.
  - Checked: `unit`, `e2e-desktop`
  - One sees: The change in storage.ts is only in sweepDisk, its comment, and what D1 needs. invalidate.test.ts and storage-failure.test.ts pass unchanged. The journey 'back from a Django editor' in reader-next/e2e/freshness.spec.ts still passes.
  - Passes when: The unit suite passes, and the desktop journeys pass in CI on the pull request.
  - If not: Take out whatever changed outside sweepDisk and D1.
- V7 A clean-up that was skipped can be seen: one console warning for each visit (D1).
  - Checked: `unit-targets`, `reader-next/src/lib/cache/storage-sweep.test.ts`
  - One sees: A spy on console.warn is called once over two failed clean-ups and one that works. The message starts with '\[cache\]' and says that the index could not be read and that nothing was removed.
  - Passes when: The count and the whole message match.
  - If not: Twice: the once-only flag is missing. Never: the failed read is still swallowed.

## Steps

### S1 A failed index read stops the clean-up before any deletion

1\. Test first. Create storage-sweep.test.ts, tagged \`// \@feature PLT-016\`. beforeEach installs a fresh fake-indexeddb IDBFactory and calls resetIdbStore, as storage.test.ts:10-13 does; afterEach calls vi.restoreAllMocks. Call the real sweepDisk. Case one: store one entry through createIdbStorage (the index knows it) and one straight into the value store (the index does not). Wrap \`open\` of this test's factory so that every transaction of the database \`sefaria-reader-meta\` throws while a switch in the test is on (storage-failure.test.ts:98-108 does this for the quota, without a switch), then call resetIdbStore. With the switch on, two clean-ups each give { removed: 0, keptBytes: 0 } and leave both keys, and getItem still returns the known entry. With the switch off, the next clean-up removes only the unknown entry. console.warn (spied and silenced) was called once, and its message starts with \`\[cache\]\` and says that the index could not be read and nothing was removed: match both parts. Case two: \`open\` of \`sefaria-reader-meta\` throws, as blocked storage does. sweepDisk resolves to the same result, both keys stay, and it warns once. On the old code this case deletes nothing but rejects. Run the file on the old code and see both cases fail. 2. In sweepDisk, put \`await entries(m)\` in a try/catch in place of the .catch on line 181. In the catch, warn once with the error, by a flag beside quotaWarned, and return { removed: 0, keptBytes: 0 }. Reset the flag in resetIdbStore. Leave everything after the read as it is, and say in the comment above sweepDisk that an unreadable index removes nothing. 3. In features.json, add this case and the new test file to the 'IndexedDB robustness' note of PLT-016; edit that line only and do not reformat the file. Add a dated entry at the top of the atlas changelog. Do not touch storage.test.ts, invalidate.test.ts or storage-failure.test.ts.

Files: `reader-next/src/lib/cache/storage.ts`, `reader-next/src/lib/cache/storage-sweep.test.ts`, `reader-next/docs/features/features.json`, `reader-next/docs/features/CHANGELOG.md`

Proves V1, V2, V3, V4, V5, V6, V7.

Done when: The new file fails on the old code and passes on the new code; the unit suite, the type check, the linter and the atlas tags pass; the three existing cache tests are unchanged.

- `unit-targets` `reader-next/src/lib/cache/storage-sweep.test.ts`, fails before the change
- `unit`
- `types`
- `lint`
- `atlas-tags`

## In scope

- sweepDisk in storage.ts stops before any deletion when the read of the index fails, which is the fault. When opening the index database throws, it already deletes nothing; it now gives the same result and warning there instead of rejecting.
- One console warning for each visit when that happens (D1), and the comment above sweepDisk.
- A new test file, storage-sweep.test.ts. The existing cache tests stay as they are.
- The Feature Atlas: the IndexedDB note of PLT-016 and one entry in its changelog.
- When opening the index database throws, today's sweepDisk already rejects before any deletion (the .catch on line 181 does not see a synchronous throw), so that case is not the reported fault; this could change whether it belongs in scope and in the before diagram.
- Done for this: the scope, V2 and case two of the test in S1 say that this case deletes nothing today and that only the result and the warning change. The before diagram shows the reported fault, a read that fails after the database has opened.

## Out of scope

- An index that can never be read, so that the clean-up never runs and stored texts grow to the browser's limit.: It was never seen. Deleting everything in that case is the fault that this story repairs, and the warning of D1 makes it visible. Reading keeps working from memory and the network. Look again when: The warning is seen in real use.
- An index read that hangs and never answers.: It deletes nothing: the clean-up waits before its first deletion. Look again when: A clean-up that never ends is seen to hold back a later one.
- The clean-up of the ref index (sweepRefIndexDisk).: It does not have this fault: it deletes only rows that it has read, so a failed read deletes nothing (ref-index.ts:58-60). Look again when: It starts to delete keys that it did not read.
- A second try within the same page view.: The clean-up runs again at the next full page load, and after a failed disk write. The story asks only for another time. Look again when: Readers who keep one page open for days fill their disk.
- A new browser journey that makes the index read fail.: The unit test runs the real clean-up against a failing index, with the same result to look at. The build cannot run a journey in a step, so a new one would first run in CI. Look again when: The fault is seen in a browser although the unit test passes.
- When opening the index database throws, getItem in storage.ts:112 also throws and returns null, so the kept text is not served from disk in that state; this could change what V1 and the goal promise for that case.: When that database cannot be opened, nothing is deleted and reading goes on from memory and the network, as today. V1 and the goal speak of a clean-up that could not read its index, and the texts are still on the device when the database opens again. Look again when: Readers are seen to load texts again that are on their device.

<!-- prettier-ignore-end -->
