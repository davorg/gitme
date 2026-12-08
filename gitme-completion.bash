# Bash completion for gitme and Git's external `find` subcommand.

_gitme_complete() {
  local cur=${COMP_WORDS[COMP_CWORD]} dir remote_url repo_name candidate
  local cache_file=${GITME_CACHE_DIR:-$HOME/.gitme}/cache
  local root entry roots word index search_count=0
  local -a dirs candidates=(-h --help -v --version --rebuild-cache)
  COMPREPLY=()

  # Git's wrapper reconstructs URLs split by readline's colon word break.
  if declare -F _get_comp_words_by_ref >/dev/null; then
    local cword
    local -a words
    _get_comp_words_by_ref -n : cur words cword
  else
    local cword=$COMP_CWORD
    local -a words=("${COMP_WORDS[@]}")
  fi

  index=1
  if [[ "${words[0]##*/}" != gitme ]]; then
    candidates+=(--all)
    # Git may have global options before the subcommand.
    while (( index < cword )) && [[ "${words[index]}" != find ]]; do
      ((index += 1))
    done
    ((index += 1))
  fi
  while (( index < cword )); do
    word=${words[index]}
    case "$word" in
      --all) ;;
      -*) return 0 ;;
      *) ((search_count += 1)) ;;
    esac
    ((index += 1))
  done
  (( search_count == 0 )) || return 0

  if [[ "$cur" != -* ]]; then
    candidates=()
    if [[ -f "$cache_file" ]]; then
      while IFS=$'\t' read -r dir remote_url || [[ -n "$dir" ]]; do
        [[ -d "$dir/.git" || -f "$dir/.git" ]] || continue
        repo_name=${dir##*/}
        candidates+=("$repo_name")
        [[ -z "$remote_url" ]] || candidates+=("$remote_url")
      done < "$cache_file"
    else
      roots=${GITME_DIRS:-$HOME/git}
      IFS=: read -r -a dirs <<< "$roots"
      for root in "${dirs[@]}"; do
        [[ -d "$root" ]] || continue
        while IFS= read -r -d '' entry; do
          dir=${entry%/.git}
          repo_name=${dir##*/}
          remote_url=$(git -C "$dir" config --get remote.origin.url 2>/dev/null) || remote_url=''
          candidates+=("$repo_name")
          [[ -z "$remote_url" ]] || candidates+=("$remote_url")
        done < <(find "$root" -name .git \( -type d -o -type f \) -prune -print0 2>/dev/null)
      done
    fi
  fi

  # Keep names with spaces intact without changing the caller's shell options.
  local existing duplicate
  while IFS= read -r candidate; do
    [[ -n "$candidate" ]] || continue
    duplicate=false
    for existing in "${COMPREPLY[@]}"; do
      [[ "$existing" != "$candidate" ]] || duplicate=true
    done
    $duplicate || COMPREPLY+=("$candidate")
  done < <(
    shopt -s nocasematch
    for candidate in "${candidates[@]}"; do
      [[ "$candidate" != "$cur"* ]] || printf '%s\n' "$candidate"
    done
  )
  # Trim URL prefixes handled by readline (e.g. https:) when available.
  if declare -F __ltrim_colon_completions >/dev/null; then
    __ltrim_colon_completions "$cur"
  elif [[ "$COMP_WORDBREAKS" == *:* && "$cur" == *:* ]]; then
    local prefix=${cur%:*} index
    for index in "${!COMPREPLY[@]}"; do
      COMPREPLY[index]=${COMPREPLY[index]#"$prefix:"}
    done
  fi
  # Ask readline to quote spaces and finish the word, including under Git's
  # completion registration, which normally enables nospace.
  compopt -o filenames +o nospace 2>/dev/null || true
}

# Git's completion loader calls _git_<subcommand>; keep its `git` registration.
_git_find() {
  _gitme_complete
}

complete -F _gitme_complete gitme
