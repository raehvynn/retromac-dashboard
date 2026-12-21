# Security

## Reporting a problem

Please report security issues privately through GitHub: open the repository's
**Security** tab and choose **Report a vulnerability**. Don't open a public issue
for anything that could put users' files or data at risk.

## What the dashboard does with your data

- By default it reads local files (your task list, git repos, the money CSVs, the Orage
  calendar, Claude Code's memory folder) and writes your task list, its side files
  and the weekly reviews.
- Optional pairing sends the full task list to a trusted SSH peer and stores local backups.
  The .toolbelt action runs a user-installed deskflow script with user permissions. Protect that folder from other writers.
  The page has a strict Content Security
  Policy and can't load anything from the internet.
- Claude Code features are optional
  (`DASH_CLAUDE=1`, off by default). Sync and weekly reviews send your task list,
  git commit subjects, changed Claude memory notes and prompts you typed into
  Claude Code to Claude through the `claude` command.
- Clicking a row only opens folders and plain documents inside your home folder,
  never executables, scripts or `.desktop` launchers.
