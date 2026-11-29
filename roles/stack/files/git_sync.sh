#!/bin/bash
# Fetch origin and check out DEMO_REVISION (or origin/HEAD). Does not delete files.
set -eu
export GIT_TERMINAL_PROMPT=0

dest="${DEST:?}"
cd "$dest"

gitc() {
  git -c safe.directory="$dest" "$@"
}

gitc fetch --prune origin
gitc remote set-head origin -a >/dev/null || true

rev="${DEMO_REVISION:-}"
if [ -z "$rev" ]; then
  target=$(gitc rev-parse --verify origin/HEAD)
elif gitc rev-parse --verify --quiet "origin/${rev}^{commit}" >/dev/null; then
  target=$(gitc rev-parse --verify "origin/${rev}^{commit}")
else
  target=$(gitc rev-parse --verify "${rev}^{commit}")
fi

current=$(gitc rev-parse HEAD)
if [ "$current" = "$target" ]; then
  echo "STATUS=ok ${current}"
  exit 0
fi

# A previous run deletes docker-compose.dev.yml. Restore it only long enough
# for checkout to proceed, then the play removes it again.
if gitc ls-files --error-unmatch docker-compose.dev.yml >/dev/null 2>&1; then
  gitc checkout -- docker-compose.dev.yml
fi

gitc checkout --detach "$target"
echo "STATUS=updated ${current} ${target}"
