"""Reject generated data, database, and cache paths from staged/tracked sets."""
import argparse
import subprocess
import sys

FORBIDDEN_DIRS = {
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache",
    "cache", "caches", "node_modules", ".venv",
}
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3", "-wal", "-shm")


def violations(paths):
    bad = []
    for original in paths:
        path = original.replace("\\", "/").strip("/")
        parts = [part.lower() for part in path.split("/") if part]
        if not parts:
            continue
        if parts[0] == "data" or any(part in FORBIDDEN_DIRS for part in parts):
            bad.append(original)
        elif parts[-1].endswith(FORBIDDEN_SUFFIXES) or parts[-1].endswith(".pyc"):
            bad.append(original)
    return bad


def git_paths(mode, revision_range=None):
    if revision_range:
        command = ["git", "diff", "--name-only", "-z", revision_range]
    else:
        command = ["git", "diff", "--cached", "--name-only", "-z"] if mode == "staged" else ["git", "ls-files", "-z"]
    result = subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return [item.decode("utf-8", "surrogateescape") for item in result.stdout.split(b"\0") if item]


def main(argv=None):
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true")
    group.add_argument("--tracked", action="store_true")
    parser.add_argument("--range", dest="revision_range", metavar="BASE..HEAD",
                        help="check changed paths in a Git revision range (names only)")
    args = parser.parse_args(argv)
    mode = "tracked" if args.tracked else "staged"
    bad = violations(git_paths(mode, args.revision_range))
    if bad:
        print("Repository guard rejected generated or private paths:", file=sys.stderr)
        for path in bad:
            print(f"  {path}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
