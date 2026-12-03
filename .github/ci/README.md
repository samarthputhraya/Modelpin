# CI install locks

`ci.yml` installs its tools from these files with `pip install --require-hashes`, so a CI run can
only install these exact files: every package of each closure is pinned by version and by
SHA-256, for every Python version (3.11 to 3.13) and platform (Linux, Windows) the jobs use.
pip itself comes from `../release/pip.txt` the same way.

| File | Used by | Input |
|---|---|---|
| `dev.txt` | `test` and `types` jobs | `pyproject.toml` extras `providers` and `dev` |
| `build.txt` | `wheel-smoke`, building the wheel | `build.in` |
| `audit.txt` | `wheel-smoke`, the pip-audit venv | `audit.in` |

Two installs stay unpinned on purpose, because their job is to install what a user gets today:
the wheel smoke test (`pip install <wheel>`) and the customer closure that pip-audit checks
(`pip install "<wheel>[providers]"`). `canary.yml` installs the latest release for the same
reason.

## Regenerate

Bump deliberately, in its own pull request, with a 7-day cooldown on new releases (the same
rule as `../release/toolchain.txt`). One command per file, from the repository root:

```
uv pip compile pyproject.toml --extra providers --extra dev --universal --python-version 3.11 --generate-hashes --annotation-style line --no-header --exclude-newer <today minus 7 days> -o .github/ci/dev.txt
uv pip compile .github/ci/build.in --universal --python-version 3.11 --generate-hashes --annotation-style line --no-header --exclude-newer <today minus 7 days> -o .github/ci/build.txt
uv pip compile .github/ci/audit.in --universal --python-version 3.11 --generate-hashes --annotation-style line --no-header --exclude-newer <today minus 7 days> -o .github/ci/audit.txt
```

`--universal` resolves one file for every interpreter and platform; `--python-version 3.11` is the
floor in `requires-python`. The `ruff` and `black` ranges in `pyproject.toml` still decide which
versions the lock may pick.
