# gitme

![Shell](https://img.shields.io/badge/shell-bash-1f425f.svg)
![Licence](https://img.shields.io/badge/licence-MIT-green.svg)
![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)

**Find your repositories with `git find`, jump into them with `gitme`.**

[View source on GitHub](https://github.com/davorg/gitme) ·
[Download the latest release](https://github.com/davorg/gitme/releases/latest)

`gitme` 1.0.0 provides two commands for finding local Git repositories by their
directory names or origin remote URLs:

- `git find` prints a repository's absolute path for use with other commands.
- `gitme` is a Bash function that calls `git find` and changes your current
  shell's working directory to the selected repository.

Both commands match case-insensitively using literal substrings. They search
repository directory names and `remote.origin.url`, including repositories
without an origin. Bash, Git and standard Unix utilities are the runtime
requirements. No additional Git configuration is needed.

## Installation

Clone the **gitme** repository, then install its executable somewhere on `$PATH`:

```bash
git clone https://github.com/davorg/gitme.git
cd gitme
mkdir -p "$HOME/.local/bin"
install -m 755 git-find "$HOME/.local/bin/git-find"
```

Add this to `~/.bashrc` if `~/.local/bin` is not already on your path:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Git automatically recognises executables named `git-<subcommand>` on `$PATH`.
The executable **`git-find`** therefore becomes **`git find`**. It also works
directly as `git-find`.

To enable directory changes, add this to `~/.bashrc`, using the actual absolute
path to your clone:

```bash
source /path/to/gitme/gitme
```

The function file is called **`gitme`**, without a `.sh` suffix. It must be
sourced by Bash: a separate executable cannot change its parent's directory.

For tab completion, first enable your distribution's Bash completion and Git
Bash completion packages, then add:

```bash
source /path/to/gitme/gitme-completion.bash
```

This enables `gitme <TAB>` and `git find <TAB>` for options, repository names
and remote URLs. It uses Git's `_git_find` completion hook and preserves Git's
existing completion registration. With no cache, completion scans the configured
roots without writing a cache. Load the completion file after any other custom
completion definitions. Reload your shell with `source ~/.bashrc`.

Install both manual pages so that `man gitme`, `man git-find` and
`git find --help` work:

```bash
mkdir -p "$HOME/.local/share/man/man1"
cp man/gitme.1.gz man/git-find.1.gz "$HOME/.local/share/man/man1/"
```

Most systems include this location automatically. If yours does not, add
`export MANPATH="$HOME/.local/share/man:${MANPATH:-}"` to `~/.bashrc`; the trailing
colon preserves the system's default manual paths. To read the pages directly
from the clone, use `man ./man/gitme.1` or `man ./man/git-find.1`.

## Usage

```bash
git find perlhacks
git find github.com/davorg
gitme perlhacks
gitme "my project"

cd "$(git find perlhacks)"
git -C "$(git find perlhacks)" status
code "$(git find perlhacks)"
```

With one match, `git find` prints its absolute path. With several matches, it
displays a numbered menu on stderr and reads a choice from terminal stdin.
Enter a number to select a repository; enter `q`, an empty line or end-of-file
(Ctrl-D) to cancel. Invalid choices prompt again. Interrupting with Ctrl-C also
stops the command. Cancellation and no matches return a non-zero status without
printing a path.

Successful searches print **only paths on stdout**. Diagnostics, menus, prompts
and cache-building notifications go to stderr, so command substitution works
even on the first search.

Use `--all` to print every match, one per line, without prompting:

```bash
git find --all github.com/davorg
git find --all "my project"
```

Unattended searches with several matches fail promptly if stdin is not a
terminal, with guidance to use `--all`. Piped menu choices are not accepted.
Single matches and `--all` work without a terminal. In scripts, check the search
status before running a dependent command:

```bash
if repo=$(git find perlhacks); then
  git -C "$repo" status
fi

if repos=$(git find --all github.com/davorg); then
  while IFS= read -r repo; do
    git -C "$repo" status --short
  done <<< "$repos"
fi
```

`gitme` changes directory only after a successful selection. Errors and cancelled
selections leave the current directory unchanged. Informational options never
attempt a directory change:

```bash
gitme --help                 # also -h
gitme --version              # also -v
gitme --rebuild-cache
git find -h                  # built-in help
git find --version           # also -v
git find --rebuild-cache
git find --help              # Git opens the installed git-find(1) manual
git-find --help              # built-in help, without man
```

`gitme` keeps its one-search-term interface; `--all` belongs to `git find`.
Quote search terms containing spaces. Missing, empty or extra arguments and
unknown options are errors.

## Configuration and caching

Set these environment variables in `~/.bashrc` before using either command:

```bash
export GITME_DIRS="$HOME/code:$HOME/projects:$HOME/scratch"
export GITME_CACHE_DIR="$HOME/.gitme"
```

`GITME_DIRS` is a colon-separated list of roots to scan recursively. It defaults
to `$HOME/git`. `GITME_CACHE_DIR` defaults to `$HOME/.gitme`. Unset or empty
variables use these defaults. Missing roots are skipped. Repositories with a
`.git` directory or file are discovered, including worktrees and submodules;
bare repositories are not included.

The cache remains at `$GITME_CACHE_DIR/cache`, or `~/.gitme/cache` by default.
Each line contains a repository path, a tab, and its origin URL (possibly empty).
Existing caches remain valid in version 1.0.0. Paths containing spaces are
supported; tabs and newlines in paths or URLs cannot be represented by this
legacy cache format. Colons cannot be used inside a configured search root.

The first search automatically builds a missing cache. Rebuilding replaces it
atomically, leaving the previous cache intact if scanning fails. Searches skip
stale entries when the repository directory or its `.git` entry no longer
exists. Rebuild after cloning or moving repositories, or changing origin URLs:

```bash
git find --rebuild-cache
# Equivalent from an interactive Bash shell:
gitme --rebuild-cache
```

An existing empty cache is valid and is not rebuilt automatically. Rebuilding
can also run from cron using `git find --rebuild-cache`, with the appropriate
`PATH` and exported configuration.

## Upgrading from earlier versions

1. Update your existing **gitme** clone.
2. Install `git-find` on `$PATH` and install both man pages as shown above.
3. Update your Bash startup file to source the actual `gitme` file, replacing
   any old reference to `gitme.sh`.
4. Export `GITME_DIRS` and `GITME_CACHE_DIR` if you customise them, so standalone
   commands inherit your settings. The function also honours earlier settings
   assigned without `export`.
5. Reload `gitme-completion.bash` and start a new Bash shell or reload `~/.bashrc`.

Keep your existing cache: no rebuild is needed solely for this upgrade.
Existing `gitme <search-term>`, help, version and rebuild commands still work.

## Development

Run the integration tests with Python 3 (standard library only):

```bash
python3 -m unittest discover -s tests -v
bash -n git-find gitme gitme-completion.bash
shellcheck --shell=bash git-find gitme gitme-completion.bash
```

Tests use temporary homes, repositories and caches, including pseudo-terminals
for interactive selection. Install `man` and Git's Bash completion to run the
manual and completion integration checks. GitHub Actions runs the tests and
ShellCheck separately from the existing README-to-Pages deployment workflow.

Editable man-page sources and compressed installation copies are in `man/`.
After changing a source, regenerate its compressed copy, for example:

```bash
gzip -n -c man/gitme.1 > man/gitme.1.gz
gzip -n -c man/git-find.1 > man/git-find.1.gz
```

See [CHANGELOG.md](https://github.com/davorg/gitme/blob/main/CHANGELOG.md) for release notes.

## Author and licence

Dave Cross ([davorg](https://github.com/davorg)).
MIT licensed; see [LICENCE](LICENCE).
