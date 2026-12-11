#!/usr/bin/env bash
# The release flow, the same every time. See RELEASING.md.
#   tools/release.sh check   vX.Y.Z   every check, then prints exactly what would go public
#   tools/release.sh publish vX.Y.Z   only after the owner said yes: push (fast-forward), release, verify
# publish refuses to run without PUBLIC_PUSH_OK=1, which is only set after an explicit yes.
#
# Private-word scan: besides home paths and email addresses, every added line is checked against
#   ~/.config/retromac-dashboard/private-words.txt   (one word or name per line, # comments; never in the repo)
# plus the names in your accounts.csv / subscriptions.csv (DASH_MONEY) and meds.csv (DASH_HEALTH).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE" || exit 1

cmd="${1:-}"; ver="${2:-}"
if [[ ! "$cmd" =~ ^(check|publish)$ || ! "$ver" =~ ^v([0-9]+)\.([0-9]+)\.([0-9]+)$ ]]; then
  echo "usage: tools/release.sh check|publish vX.Y.Z" >&2; exit 2
fi
maj="${BASH_REMATCH[1]}"; min="${BASH_REMATCH[2]}"; pat="${BASH_REMATCH[3]}"
roman=(0 I II III IV V VI VII VIII IX X)
mark="Mark ${roman[$maj]}.${min}"; [ "$pat" != 0 ] && mark="${mark}.${pat}"

fail=0
ok()   { printf '  ok    %s\n' "$*"; }
bad()  { printf '  FAIL  %s\n' "$*"; fail=1; }
warn() { printf '  note  %s\n' "$*"; }

echo "== $ver ($mark): checks"

# 1. branch, clean tree, fast-forward
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] && ok "on main" || bad "not on main"
[ -z "$(git status --porcelain)" ] && ok "working tree clean" || bad "uncommitted changes (commit them first: what is checked is what is pushed)"
git fetch -q origin main 2>/dev/null || bad "could not fetch origin"
if git merge-base --is-ancestor origin/main HEAD; then ok "fast-forward of origin/main"; else bad "origin/main is not an ancestor of HEAD (never force-push; rebase first)"; fi
ahead=$(git rev-list --count origin/main..HEAD)
[ "$ahead" -gt 0 ] && ok "$ahead commit(s) to push" || warn "nothing new to push"

# 2. version not used yet
if git rev-parse -q --verify "refs/tags/$ver" >/dev/null || git ls-remote --exit-code --tags origin "$ver" >/dev/null 2>&1; then
  bad "tag $ver already exists"
else ok "tag $ver is free"; fi

# 3. docs
heading=$(grep -m1 -E "^## ${ver//./\\.} — ${mark}: " CHANGELOG.md || true)
[ -n "$heading" ] && ok "CHANGELOG: ${heading#\#\# }" || bad "CHANGELOG.md needs a heading '## $ver — $mark: <name> (YYYY-MM)'"
grep -qE "^# .*${mark//./\\.}( |$)" README.md && ok "README title says $mark" || bad "README.md title should say '$mark'"
git diff --quiet origin/main..HEAD -- HANDOFF.md && warn "HANDOFF.md not changed in this release" || ok "HANDOFF.md updated"
git diff --quiet origin/main..HEAD -- docs/DEVLOG.md && warn "docs/DEVLOG.md not changed in this release" || ok "DEVLOG updated"

# 4. tests
if out=$(/usr/bin/python3 -m unittest discover tests 2>&1); then ok "tests: $(grep -oE 'Ran [0-9]+ tests' <<<"$out")"
else bad "tests fail"; tail -20 <<<"$out" | sed 's/^/        /'; fi

# 5. commit emails: every commit going out must use a GitHub no-reply address
email=$(git config user.email)
[[ "$email" == *@users.noreply.github.com ]] && ok "git user.email is the no-reply address" || bad "git user.email is '$email' (use the GitHub no-reply address)"
leaks=$(git log --format='%ae%n%ce' origin/main..HEAD | sort -u | grep -v '@users.noreply.github.com$' || true)
[ -z "$leaks" ] && ok "every outgoing commit uses a no-reply address" || bad "commits with other emails: $leaks"

# 6. private data in the added lines
added=$(git diff origin/main..HEAD --no-color -U0 -- . ':(exclude)*.png' | grep -E '^\+[^+]' || true)
hits=$(grep -nE "/home/[a-z]|/Users/[A-Za-z]" <<<"$added" || true)
[ -z "$hits" ] && ok "no home paths" || { bad "home paths in the diff:"; sed 's/^/        /' <<<"$hits"; }
hits=$(grep -oE "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}" <<<"$added" | sort -u \
       | grep -vE '@(users\.noreply\.github\.com|example\.(com|org)|anthropic\.com)$' || true)
[ -z "$hits" ] && ok "no email addresses" || { bad "email addresses in the diff:"; sed 's/^/        /' <<<"$hits"; }
words=$(
  { grep -vE '^\s*(#|$)' "$HOME/.config/retromac-dashboard/private-words.txt" 2>/dev/null
    /usr/bin/python3 -I - <<'PY'
import csv, os, sys
sys.path.insert(0, os.getcwd())
import config
for folder, name in ((config.MONEY_DIR, "accounts.csv"), (config.MONEY_DIR, "subscriptions.csv"), (config.HEALTH_DIR, "meds.csv")):
    try:
        for r in csv.DictReader(open(os.path.join(folder, name), newline="", encoding="utf-8")):
            n = (r.get("name") or "").strip()
            if len(n) >= 4 and not n.upper().startswith("EXAMPLE"):
                print(n)
    except OSError:
        pass
PY
  } | sort -u)
n=0; hits=""
while IFS= read -r w; do
  [ -z "$w" ] && continue; n=$((n + 1))
  h=$(grep -iwF -- "$w" <<<"$added" | head -3 || true)
  [ -n "$h" ] && hits+="[$w]"$'\n'"$h"$'\n'
done <<<"$words"
[ -z "$hits" ] && ok "none of $n private words/names" || { bad "private words in the diff:"; sed 's/^/        /' <<<"$hits"; }
[ -f "$HOME/.config/retromac-dashboard/private-words.txt" ] || warn "no private-words.txt: only paths, emails and CSV names were checked"

# 7. what goes out
echo
echo "== what would go public"
git log --format='  %h %s' origin/main..HEAD
git diff --stat origin/main..HEAD | sed 's/^/  /'
new=$(git diff --name-only --diff-filter=A origin/main..HEAD)
[ -n "$new" ] && { echo "  new files:"; sed 's/^/    /' <<<"$new"; }
imgs=$(git diff --name-only origin/main..HEAD -- '*.png')
[ -n "$imgs" ] && { echo "  images to look at before saying yes (the scan cannot read them):"; sed 's/^/    /' <<<"$imgs"; }

echo
if [ "$fail" != 0 ]; then echo "== NOT READY: fix the FAIL lines above"; exit 1; fi
if [ "$cmd" = check ]; then
  echo "== READY. Show the owner the list above; after a clear yes: PUBLIC_PUSH_OK=1 tools/release.sh publish $ver"
  exit 0
fi

# ---------------------------------------------------------------- publish
if [ "${PUBLIC_PUSH_OK:-}" != 1 ]; then
  echo "publish needs PUBLIC_PUSH_OK=1, set only after the owner said yes to the list above" >&2; exit 1
fi
title="RetroMac Dashboard — ${mark} (${ver}): $(sed -E 's/^## [^:]+: //; s/ \([0-9-]+\)$//' <<<"$heading")"
notes=$(mktemp); trap 'rm -f "$notes"' EXIT
awk -v h="$heading" '$0 == h {on=1; next} on && /^## / {exit} on {print}' CHANGELOG.md > "$notes"
echo "== pushing (fast-forward)"
PUBLIC_PUSH_OK=1 git push origin HEAD:main || exit 1
echo "== release: $title"
gh release create "$ver" --target main --title "$title" --notes-file "$notes" || exit 1
echo "== verifying public commit emails"
repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)
bad_pub=$(gh api "repos/$repo/commits?sha=main&per_page=10" -q '.[].commit.author.email, .[].commit.committer.email' \
          | sort -u | grep -vE '@users\.noreply\.github\.com$|^noreply@github\.com$' || true)
[ -z "$bad_pub" ] && echo "  ok    public commits use no-reply addresses" || { echo "  FAIL  public commits show: $bad_pub"; exit 1; }
gh release view "$ver" --json url -q .url
