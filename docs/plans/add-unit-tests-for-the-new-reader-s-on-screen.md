<!-- prettier-ignore-start -->

# New Reader: unit tests for the on-screen Hebrew keyboard

The plan as it was approved: its goal, decisions, checks, steps and scope. Code wrote this file, and an edit here changes nothing. A change of the plan needs an addition and a person's yes.

## Goal

A mistake in where the New Reader's Hebrew keyboard puts a letter, in Shift and Caps, or in how the keyboard closes makes a unit test fail. Only test files change.

reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.tsx:41 works out where a typed letter goes, and VirtualKeyboard.tsx:23 which letter a key gives. Neither component has a test file of its own.

## Who said yes

- The plan, version 1, approved by yotam on 2026-12-30 06:37 UTC. Hash: `5750d767178b203fbd31bb5f405d66bc26d6554ea0a6d1d96d56fe9b37181a46`

## Decisions

- D1 Where do the new tests go? **a, One new test file beside each component; the header's tests stay** (suggested, and accepted with the plan)
  - The tests of the header's search box already cover part of this through the whole box (HeaderSearch.test.tsx:82). Three search boxes use the same launcher.
  - It decides which test fails when the keyboard breaks, and whether the story's list is covered in one place.
  - a, One new test file beside each component; the header's tests stay; gain: A failure names the keyboard, not the header. The whole list of the story is in one folder.; cost: Shift, Backspace and Escape are tested in two places.; this was suggested
  - b, Add only the missing cases to HeaderSearch.test.tsx; gain: No repetition and a smaller change.; cost: The keyboard stays without tests of its own, and a change to the header can break or hide them.
  - c, New files, and move the header's keyboard tests into them; gain: Each case is in one place.; cost: The header loses the proof that its own box and the keyboard work together.

## How we know that it works

- V1 A key types at the caret.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`
  - One sees: The box holds שלום with the caret after the second letter. The key ב gives שלבום, and the caret is then right after the new letter.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V2 A key replaces a selection.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`
  - One sees: The box holds שלום with the two middle letters selected. The key ב gives שבם, and the caret is after the new letter with nothing selected.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V3 Backspace removes one letter.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`
  - One sees: The box holds שלום with the caret after the second letter. Backspace gives שום, with the caret after the first letter. With the caret at the start, Backspace leaves the text as it is.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V4 Shift applies to one key only.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/VirtualKeyboard.test.tsx`
  - One sees: After Shift, the first letter key gives its second face (A) and the next press of the same key gives ש. The Shift keys show pressed, then not pressed.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V5 Caps stays on.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/VirtualKeyboard.test.tsx`
  - One sees: After Caps, two letter keys in a row give their second faces (A, S), and the Caps key still shows pressed. A second press of Caps gives ש again.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V6 Escape closes the keyboard.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`
  - One sees: With the keyboard open, Escape takes the group 'Hebrew keyboard' off the page and the launcher shows aria-expanded false.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V7 A click outside closes the keyboard, and a click in the search box or on a key does not.
  - Checked: `unit-targets`, `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`
  - One sees: The keyboard is still there after a click in the box and after a key. After a click on a button outside, it is gone.
  - Passes when: The named test passes.
  - If not: First check the test's own set-up. If the keyboard itself is wrong, stop and report the fault to a person; do not change the component in this story.
- V8 The other tests of the New Reader still pass, with the two components unchanged.
  - Checked: `unit`, `types`, `lint`, `atlas-tags`
  - One sees: The whole unit suite passes, including the keyboard tests of HeaderSearch and SidebarSearch and the architecture rules. The steps name two new test files and no other file.
  - Passes when: All four checks pass.
  - If not: Correct the new test files. No existing test and no component changes in this story.

## Steps

### S1 Test Shift and Caps in VirtualKeyboard

New file. Render VirtualKeyboard with a spy for onType and one for onControl, press the keys with user-event, and check the letters that onType gets in order and aria-pressed on Shift and Caps. There are two Shift keys: take the first. Tag the describe with '// \@feature SRC-017'. Before the step is done, break each rule once in the component by hand (Shift stays on; Caps goes off after a key), see the test fail, and put the component back.

Files: `reader-next/src/ui/VirtualKeyboard/VirtualKeyboard.test.tsx`

Proves V4, V5, V8.

Done when: Both rules have a test that passes on today's component and fails when the rule is broken.

- `unit-targets` `reader-next/src/ui/VirtualKeyboard/VirtualKeyboard.test.tsx`, fails before the change
- `types`
- `lint`
- `atlas-tags`

### S2 Test the caret, the selection, Backspace and closing in KeyboardLauncher

New file. A small harness has a text box with its value in state, a ref to it, the launcher with focused set, and a button outside. Set the caret or the selection with setSelectionRange, press the keys with user-event, and check the box's value and its selectionStart and selectionEnd. Use the texts and results of V1 to V3. For closing: Escape; a click on the outside button; and a click in the box and on a key, which leave it open. Tag the describe with '// \@feature SRC-017'. Before the step is done, break each rule once in the component by hand, see the test fail, and put the component back.

Files: `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`

Proves V1, V2, V3, V6, V7, V8.

Done when: Each of the five rules has a test that passes on today's component and fails when the rule is broken.

- `unit-targets` `reader-next/src/ui/VirtualKeyboard/KeyboardLauncher.test.tsx`, fails before the change
- `types`
- `lint`
- `atlas-tags`

## In scope

- Two new test files, one for each component, tagged with the Feature Atlas id SRC-017.

## Out of scope

- Any change to KeyboardLauncher.tsx, VirtualKeyboard.tsx or the key layout.: The story asks for tests only. Look again when: A new test shows a fault in the keyboard.
- Tests for Alt-Gr, Tab and Enter.: The story does not list them. The faces that Alt-Gr gives are tested in hebrew.test.ts. Look again when: One of them changes.

<!-- prettier-ignore-end -->
