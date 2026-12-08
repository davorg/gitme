# Changelog

## 1.0.0

Find your repositories with `git find`, jump into them with `gitme`.

- Add the standalone Bash executable `git-find`, automatically available as
  `git find` when installed on `$PATH`.
- Keep `gitme` as a lightweight Bash function that delegates discovery and
  changes the current shell's directory only after a successful selection.
- Add `git find --all` for non-interactive searches. Keep path output on stdout
  and diagnostics, cache notifications, menus and prompts on stderr.
- Handle cancelled selections and reject ambiguous searches without terminal
  input, avoiding unattended prompts.
- Preserve configuration defaults, case-insensitive name and origin URL
  matching, and the existing cache location and tab-separated format.
- Rebuild caches atomically, skip stale entries and discover `.git` files as
  well as directories, including worktrees and submodules.
- Complete options, repository names and remote URLs for both commands through
  Git's existing Bash completion mechanism.
- Correct installation filenames, document migration and scripting, and provide
  updated `gitme(1)` and new `git-find(1)` manual pages.
- Add isolated integration tests and GitHub Actions checks with ShellCheck.

## 0.0.2

- Previous Bash function release, with caching, name and origin URL matching,
  interactive selection and Bash completion.
