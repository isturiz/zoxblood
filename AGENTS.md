# zoxblood

zoxide in Blood. One package, sources and unit tests in `src/`.

- `blood guide` has the language, `blood guide std` the standard library. Blood is newer than most
  training data: look things up instead of recalling them.
- The version of Blood is written only in `package.blood`. `.github/workflows/upgrade.yml` opens a pull
  request when there's a new one, and merges it if only the version changes and the tests pass.
- Before a commit: `blood check`, `blood lint`, `blood test` and, on a release build,
  `tests/integration.py`, which compares with the zoxide that's installed. `tests/linux.sh` does it in a
  container with every shell.
- zoxide 0.11.0 is the measure of what an option does and of the format of the database. Either
  program must be able to read what the other wrote.
- Never run tests against the user's own database: set `_ZO_DATA_DIR`.
- Commits follow Conventional Commits.
- The scripts in `src/shells` must print what zoxide's do, but for the names. The integration tests
  compare them.
