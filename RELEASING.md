# Releasing

This repo is public. Every update goes out the same way, so nothing private slips through and the
history stays clean. `tools/release.sh` does the checking; a person says yes before anything is pushed.

## Versions and names

`vMAJOR.MINOR.PATCH`, named after what it adds: `v1.3.0` is **Mark I.3**, `v1.2.2` is **Mark I.2.2**.
A new feature or tab bumps MINOR; a fix bumps PATCH.

## The flow

1. **Finish the work** on `main` (or a branch fast-forwarded into it). Tests pass:
   `python3 -m unittest discover tests`. Run the window once: `tools/restart-dashboard.sh`.
2. **Update the docs** in the same commits:
   - `CHANGELOG.md`: a heading `## vX.Y.Z — Mark I.N: <Name> (YYYY-MM)` with the changes.
   - `README.md`: the title (`# RetroMac Dashboard — Mark I.N`), the feature list, settings and privacy notes.
   - `HANDOFF.md` (state, next steps) and `docs/DEVLOG.md` (a dated entry).
   - `AGENTS.md` if files or rules changed; the help tab in `dashboard.html` if the UI changed.
   - Screenshots if the UI changed: `tools/screenshots/make-screenshots.sh` (fake data only). Look at every image.
3. **Check:** `tools/release.sh check vX.Y.Z`. It refuses a dirty tree, a non-fast-forward, a used tag, a
   missing changelog heading or README title, failing tests, non-no-reply commit emails, and any added line
   with a home path, an email address, or a word from your private list. Fix every `FAIL`.
4. **Ask.** Show the owner the "what would go public" list it prints (commits, files, new files, images)
   and get a clear yes for this release. A yes for an earlier release does not count.
5. **Publish:** `PUBLIC_PUSH_OK=1 tools/release.sh publish vX.Y.Z`. It re-runs every check, pushes by
   fast-forward, creates the GitHub release from the changelog section, and checks that the public commits
   show only no-reply addresses.
6. **After:** note the release in `HANDOFF.md` ("vX.Y.Z is public"), commit that locally; it goes out with
   the next release.

## Rules

- Never force-push `main` and never squash-merge in the GitHub web UI (it can credit your real email).
- Every commit uses the GitHub no-reply address: `git config user.email <id>+<user>@users.noreply.github.com`.
- Private words (names, clients, places) go in `~/.config/retromac-dashboard/private-words.txt`, one per line,
  outside the repo. The names in your `accounts.csv`, `subscriptions.csv` and `meds.csv` are checked too.
- Optional local guard: a `.git/hooks/pre-push` that refuses pushes to the public remote unless
  `PUBLIC_PUSH_OK=1` is set.
