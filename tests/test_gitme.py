"""Isolated integration tests; run with python3 -m unittest discover -s tests -v."""

import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
import unittest


PROJECT = Path(__file__).resolve().parents[1]


class GitmeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gitme-tests-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / "git"
        self.root.mkdir()
        self.cache = self.home / ".gitme" / "cache"
        # No actual user Git configuration, aliases, cache or repositories.
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("GIT_", "GITME_", "BASH_"))}
        self.env.update(HOME=str(self.home), PATH=f"{PROJECT}:{os.environ['PATH']}",
                        GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", TERM="dumb")
        self.alpha = self.repo("Alpha")
        self.beta = self.repo("Beta Project", "https://example.org/Team/tools.git")

    def run_cmd(self, args, **kwargs):
        return subprocess.run(args, env=self.env, cwd=self.home,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=8, **kwargs)

    def find(self, *args):
        return self.run_cmd(["git", "find", *args])

    def shell(self, code, *args):
        return self.run_cmd(["bash", "--noprofile", "--norc", "-c", code,
                             "test", *map(str, args)])

    def jump(self, *args):
        return self.shell('source "$1/gitme"; shift; gitme "$@"; '
                          'status=$?; printf "%s\\n" "$PWD"; exit "$status"',
                          PROJECT, *args)

    def repo(self, name, remote=""):
        path = self.root / name
        path.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(path)], env=self.env, check=True)
        if remote:
            subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote],
                           env=self.env, check=True)
        return path

    def assert_path(self, result, path):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{path}\n")

    def test_native_git_subcommand_and_direct_executable(self):
        self.assert_path(self.find("Alpha"), self.alpha)
        self.assert_path(self.run_cmd([str(PROJECT / "git-find"), "Alpha"]), self.alpha)

    def test_cache_creation_format_and_output_streams(self):
        result = self.find("Alpha")
        self.assert_path(result, self.alpha)
        self.assertIn("Building repository cache", result.stderr)
        self.assertIn("Cache rebuilt: 2 repositories", result.stderr)
        self.assertEqual(self.cache.read_text(),
                         f"{self.alpha}\t\n{self.beta}\thttps://example.org/Team/tools.git\n")
        self.assertEqual(self.find("Alpha").stderr, "")

    def test_case_insensitive_and_literal_matching(self):
        self.assert_path(self.find("aLPHa"), self.alpha)
        literal = self.repo("literal[1]*")
        self.find("--rebuild-cache")
        self.assert_path(self.find("[1]*"), literal)
        self.assertNotEqual(self.find("[a-z]").returncode, 0)

    def test_remote_url_and_spaces(self):
        self.assert_path(self.find("EXAMPLE.ORG/team"), self.beta)
        self.assert_path(self.find("Beta Project"), self.beta)

    def test_zero_matches(self):
        result = self.find("missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("No matching repositories", result.stderr)

    def test_rebuild_and_new_repositories(self):
        self.find("Alpha")
        gamma = self.repo("Gamma")
        self.assertNotEqual(self.find("Gamma").returncode, 0)
        result = self.find("--rebuild-cache")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("3 repositories", result.stderr)
        self.assert_path(self.find("Gamma"), gamma)
        self.assertEqual(list(self.cache.parent.glob("cache.*")), [])

    def test_existing_cache_used_without_rebuilding(self):
        self.cache.parent.mkdir()
        # Old caches may contain duplicate entries and lack a final newline.
        old = f"{self.beta}\tssh://old.example/legacy.git\n{self.beta}\tssh://old.example/legacy.git"
        self.cache.write_text(old)
        self.env["GITME_DIRS"] = str(self.home / "not-scanned")
        self.assert_path(self.find("legacy"), self.beta)
        self.assertEqual(self.cache.read_text(), old)
        self.assertNotEqual(self.find("Alpha").returncode, 0)

    def test_stale_cache_entries(self):
        self.find("--rebuild-cache")
        shutil.rmtree(self.alpha)
        self.assertNotEqual(self.find("Alpha").returncode, 0)
        shutil.rmtree(self.beta / ".git")
        self.assertNotEqual(self.find("tools").returncode, 0)

    def test_all(self):
        first = self.repo("match-one")
        second = self.repo("match-two")
        result = self.find("--all", "match-")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [str(first), str(second)])
        self.assertNotIn("Select", result.stderr)
        self.assert_path(self.find("--all", "Alpha"), self.alpha)
        self.assertNotEqual(self.find("--all", "missing").returncode, 0)

    def test_noninteractive_multiple_matches(self):
        self.repo("Alpha-two")
        result = self.find("Alpha")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("--all", result.stderr)
        # Piped choices are not a terminal, even if they contain a valid number.
        result = subprocess.run(["git", "find", "Alpha"], env=self.env,
                                input="1\n", capture_output=True, text=True, timeout=8)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def interactive(self, args, answers):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        proc = subprocess.Popen(args, env=self.env, cwd=self.home, stdin=slave,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)
        os.close(slave)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        # Wait for each prompt before typing, including EOF and retry tests.
        diagnostic = b""
        deadline = time.monotonic() + 8
        for answer in answers:
            while b"q to cancel): " not in diagnostic.rsplit(b"\n", 1)[-1]:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([proc.stderr], [], [], remaining)[0]:
                    self.fail("Timed out waiting for interactive prompt")
                data = os.read(proc.stderr.fileno(), 4096)
                if not data:
                    self.fail(f"Command exited before prompting: {diagnostic!r}")
                diagnostic += data
            if answer is None:
                os.killpg(proc.pid, signal.SIGINT)
            else:
                os.write(master, answer)
            # Clear the prompt marker, keeping collected output for assertions.
            diagnostic += b"\n"
        stdout, stderr = proc.communicate(timeout=8)
        return proc.returncode, stdout.decode(), (diagnostic + stderr).decode()

    def test_interactive_selection_and_retry(self):
        second = self.repo("Alpha-two")
        code, out, err = self.interactive(["git", "find", "Alpha"],
                                          [b"invalid\n", b"2\n"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out, f"{second}\n")
        self.assertIn("1) ", err)
        self.assertIn("Invalid selection", err)

    def test_interactive_cancellation_and_eof(self):
        self.repo("Alpha-two")
        for answer in (b"q\n", b"\n", b"\x04"):
            with self.subTest(answer=answer):
                code, out, err = self.interactive(["git", "find", "Alpha"], [answer])
                self.assertNotEqual(code, 0)
                self.assertEqual(out, "")
                self.assertIn("cancelled", err)

    def test_interactive_interrupt(self):
        self.repo("Alpha-two")
        code, out, _ = self.interactive(["git", "find", "Alpha"], [None])
        # subprocess reports a signalled Git parent as -SIGINT; a shell sees 130.
        self.assertEqual(128 - code if code < 0 else code, 130)
        self.assertEqual(out, "")

    def test_gitme_changes_directory_and_preserves_shell_options(self):
        self.assert_path(self.jump("Beta Project"), self.beta)
        result = self.shell('source "$1/gitme"; shopt -s nocasematch; '
                            'set -u; gitme Alpha; shopt -q nocasematch; '
                            'printf "%s\\n" "$PWD"', PROJECT)
        self.assert_path(result, self.alpha)

    def test_gitme_failure_and_informational_options_preserve_directory(self):
        for args in (("missing",), (), ("--all", "Alpha"), ("--bad",), ("Alpha", "Beta")):
            with self.subTest(args=args):
                result = self.jump(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, f"{self.home}\n")
        for option in ("--help", "-h", "--version", "-v", "--rebuild-cache"):
            with self.subTest(option=option):
                result = self.jump(option)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines()[-1], str(self.home))
        self.assertEqual(self.jump("--version").stdout.splitlines()[0], "gitme version 1.0.0")

    def test_gitme_multiple_matches_and_cancellation(self):
        second = self.repo("Alpha-two")
        code = ('source "$1/gitme"; gitme Alpha; status=$?; '
                'printf "%s\\n" "$PWD"; exit "$status"')
        args = ["bash", "--noprofile", "--norc", "-c", code, "test", str(PROJECT)]
        status, out, err = self.interactive(args, [b"2\n"])
        self.assertEqual(status, 0, err)
        self.assertEqual(out, f"{second}\n")
        status, out, err = self.interactive(args, [b"q\n"])
        self.assertNotEqual(status, 0)
        self.assertEqual(out, f"{self.home}\n")

    def test_help_version_and_invalid_arguments(self):
        for args in (("-h",), ("--version",), ("-v",)):
            result = self.find(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1.0.0", result.stdout)
        result = self.run_cmd([str(PROJECT / "git-find"), "--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--all", result.stdout)
        self.assertFalse(self.cache.exists())
        for args in ((), ("",), ("--bad",), ("--all",), ("one", "two"),
                     ("--version", "extra"), ("--rebuild-cache", "extra"),
                     ("--all", "--version"), ("--help", "extra")):
            with self.subTest(args=args):
                result = self.run_cmd([str(PROJECT / "git-find"), *args])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("Usage:", result.stderr)

    def test_git_help_uses_installed_manual(self):
        # Git handles `git find --help` before invoking git-find.
        man = self.home / "manuals" / "man1"
        man.mkdir(parents=True)
        shutil.copy(PROJECT / "man/git-find.1.gz", man)
        self.env.update(MANPATH=str(man.parent), GIT_PAGER="cat", MANPAGER="cat")
        result = self.find("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1.0.0", result.stdout)

    def test_configuration_relative_roots_and_overlapping_roots(self):
        self.env["GITME_DIRS"] = f"git:{self.root}:{self.home / 'absent'}"
        self.env["GITME_CACHE_DIR"] = str(self.home / "cache with spaces")
        result = self.find("--all", "Alpha")
        self.assert_path(result, self.alpha)
        cache = self.home / "cache with spaces/cache"
        self.assertEqual(len(cache.read_text().splitlines()), 2)

    def test_unexported_legacy_configuration(self):
        alternate = self.home / "legacy cache"
        result = self.shell('GITME_DIRS="$2"; GITME_CACHE_DIR="$3"; '
                            'source "$1/gitme"; gitme Alpha; '
                            'status=$?; printf "%s\\n" "$PWD"; exit "$status"',
                            PROJECT, self.root, alternate)
        self.assert_path(result, self.alpha)
        self.assertTrue((alternate / "cache").is_file())
        self.assertFalse(self.cache.exists())

    def test_cdpath_does_not_contaminate_paths(self):
        self.env.update(GITME_DIRS="git", CDPATH=str(self.home))
        self.assert_path(self.find("Alpha"), self.alpha)
        self.assert_path(self.jump("Beta Project"), self.beta)

    def test_case_distinct_repositories_are_not_deduplicated(self):
        other = self.repo("alpha")
        result = self.find("--all", "ALPHA")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [str(self.alpha), str(other)])

    def test_rebuild_failure_preserves_existing_cache(self):
        self.find("Alpha")
        original = self.cache.read_bytes()
        fakebin = self.home / "fakebin"
        fakebin.mkdir()
        find = fakebin / "find"
        find.write_text("#!/bin/sh\nexit 1\n")
        find.chmod(0o755)
        self.env["PATH"] = f"{fakebin}:{self.env['PATH']}"
        result = self.find("--rebuild-cache")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.cache.read_bytes(), original)
        self.assertEqual(list(self.cache.parent.glob("cache.*")), [])

    def test_empty_cache_and_no_origin(self):
        self.assert_path(self.find("Alpha"), self.alpha)
        self.cache.write_text("")
        self.assertNotEqual(self.find("Alpha").returncode, 0)
        self.assertEqual(self.cache.read_text(), "")

    def test_gitfile_repository(self):
        external = self.home / "external.git"
        repo = self.root / "gitfile"
        subprocess.run(["git", "init", "-q", "--separate-git-dir", str(external), str(repo)],
                       env=self.env, check=True)
        self.assert_path(self.find("gitfile"), repo)

    def completion(self, words, cache=True, git_completion=False, full_completion=False):
        if cache:
            self.find("--rebuild-cache")
        setup = ""
        function = "_gitme_complete"
        if git_completion:
            setup = ('source /usr/share/bash-completion/completions/git; '
                     'before=$(complete -p git); ')
            function = "__git_wrap__git_main"
        if full_completion:
            setup = 'source /usr/share/bash-completion/bash_completion; ' + setup
        quoted = " ".join(shlex.quote(word) for word in words)
        # Readline splits URLs at ':' in COMP_WORDS, not in the actual line.
        line = shlex.quote(" ".join(words).replace(" : ", ":"))
        code = (setup + 'source "$1/gitme-completion.bash"; '
                f'COMP_WORDS=({quoted}); COMP_CWORD={len(words) - 1}; '
                f'COMP_LINE={line}; COMP_POINT=${{#COMP_LINE}}; '
                f'{function}; '
                'printf "%s\\n" "${COMPREPLY[@]}"; ')
        if git_completion:
            code += '[[ "$before" == "$(complete -p git)" ]]'
        result = self.shell(code, PROJECT)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_completion_names_options_and_spaces(self):
        self.assertEqual(self.completion(["gitme", "bETA"]), ["Beta Project"])
        self.assertIn("--rebuild-cache", self.completion(["gitme", "--"]))
        self.assertNotIn("--all", self.completion(["gitme", "--"]))
        self.assertIn("--all", self.completion(["git", "find", "--"]))
        self.assertEqual(self.completion(["gitme", "https"]),
                         ["https://example.org/Team/tools.git"])
        self.cache.unlink()
        self.assertEqual(self.completion(["gitme", "Beta"], cache=False), ["Beta Project"])
        self.assertFalse(self.cache.exists())

    @unittest.skipUnless(Path("/usr/share/bash-completion/completions/git").is_file(),
                         "System Git Bash completion is not installed")
    def test_existing_git_completion_integration(self):
        self.assertEqual(self.completion(["git", "find", "Beta"], git_completion=True),
                         ["Beta Project"])
        self.assertIn("--all", self.completion(["git", "find", "--"], git_completion=True))
        self.assertEqual(self.completion(["git", "find", "--all", "Alpha"],
                                         git_completion=True), ["Alpha"])
        self.assertEqual(self.completion(["git", "find", "https", ":", "//ex"],
                                         git_completion=True), ["//example.org/Team/tools.git"])

    @unittest.skipUnless(Path("/usr/share/bash-completion/bash_completion").is_file(),
                         "System bash-completion is not installed")
    def test_full_bash_completion_integration(self):
        self.assertEqual(self.completion(["git", "find", "Beta"], git_completion=True,
                                         full_completion=True), ["Beta Project"])
        self.assertEqual(self.completion(["git", "find", "https", ":", "//ex"],
                                         git_completion=True, full_completion=True),
                         ["//example.org/Team/tools.git"])


if __name__ == "__main__":
    unittest.main()
