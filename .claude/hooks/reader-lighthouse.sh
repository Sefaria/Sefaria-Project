#!/usr/bin/env bash
# Claude Code Stop hook, on the reader-next branch only: when a turn that changed the new reader (reader-next/) ends, measure three of its
# pages with Lighthouse and tell the agent if one got slower. The work, and how it decides to run at all, is in
# reader-next/scripts/lighthouse/hook.mjs.
#
# Exit 2 hands stderr to the agent, which keeps working. Anything that goes wrong ends in 0: this check never blocks on its own failure.
# Off: READER_LIGHTHOUSE_HOOK=0, for example in .claude/settings.local.json: { "env": { "READER_LIGHTHOUSE_HOOK": "0" } }
set -uo pipefail

[[ "${READER_LIGHTHOUSE_HOOK:-}" == "0" ]] && exit 0

# from this file, not CLAUDE_PROJECT_DIR, so the checkout measured is the one the hook belongs to
script="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../reader-next/scripts/lighthouse" 2>/dev/null && pwd)/hook.mjs"
command -v node >/dev/null && [[ -f "$script" ]] || exit 0

node "$script"
[[ $? -eq 2 ]] && exit 2
exit 0
