#!/bin/bash
# Copy several texts to another environment with move_draft_text.py (all versions of each).
#
# Usage: move_many_texts.sh -d <dest|prod> [-k apikey] [-l 0|1|2] [-s step] [--noindex] [--overwrite-index] "Title 1" "Title 2" ...
# Exits non-zero if any text failed; the failed titles are listed at the end.

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
links=2
extra_args=()
books=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    -k) apikey="$2"; shift 2 ;;
    -d) dest="$2"; shift 2 ;;
    -l) links="$2"; shift 2 ;;
    -s) extra_args+=(-s "$2"); shift 2 ;;
    --noindex|--overwrite-index) extra_args+=("$1"); shift ;;
    *) books+=("$1"); shift ;;
  esac
done

if [[ -z "$dest" ]]; then
  echo "Error: -d <destination> is required (e.g. -d prod or -d https://<cauldron>.cauldron.sefaria.org)" >&2
  exit 2
fi
if [[ "$dest" == "prod" ]]; then
  dest="https://www.sefaria.org"
fi
if [[ -n "$apikey" ]]; then
  extra_args+=(-k "$apikey")
fi

red=$'\033[31m'
reset=$'\033[0m'
failed=()

echo "destination: $dest, links: $links, books: ${#books[@]}"

for book in "${books[@]}"; do
  echo -e "\n====== $book ======"
  python -u "$script_dir/move_draft_text.py" "$book" -d "$dest" -l "$links" -v all "${extra_args[@]}" 2>&1 |
    while IFS= read -r line; do
      if [[ "$line" == *[Ee]rror* ]]; then
        echo "${red}${line}${reset}"
      else
        echo "$line"
      fi
    done
  if [[ ${PIPESTATUS[0]} -ne 0 ]]; then
    failed+=("$book")
  fi
done

if [[ ${#failed[@]} -gt 0 ]]; then
  echo -e "\n${red}Failed (${#failed[@]}):${reset}"
  printf '  %s\n' "${failed[@]}"
  exit 1
fi
echo -e "\nAll ${#books[@]} queued. Version/link results arrive asynchronously from the destination's Celery tasks."
