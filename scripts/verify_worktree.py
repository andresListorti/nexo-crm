"""Run lint and tests from any git worktree of this repo.

Finds the main checkout through git's common dir, then uses its api/.venv and its
git-ignored .env (local dev database credentials). Nothing secret is printed.
"""

import os
import subprocess
import sys
from pathlib import Path

here = Path.cwd()
common = subprocess.run(
    ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
    capture_output=True, text=True, check=True, cwd=here,
).stdout.strip()
main_repo = Path(common).parent
worktree = Path(
    subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                   text=True, check=True, cwd=here).stdout.strip()
)
scripts = "Scripts" if os.name == "nt" else "bin"
venv = main_repo / "api" / ".venv" / scripts
env = {**os.environ, "NEXO_ENV_FILE": str(main_repo / ".env")}
api = worktree / "api"

for cmd in (
    [str(venv / "ruff"), "check", ".", "--no-cache"],
    [str(venv / "python"), "-m", "pytest", "-q", "-p", "no:cacheprovider"],
):
    print("$", " ".join(Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd)), flush=True)
    code = subprocess.run(cmd, cwd=api, env=env).returncode
    if code != 0:
        sys.exit(code)
