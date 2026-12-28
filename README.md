# zoxblood

The smarter `cd` you know from [zoxide](https://github.com/ajeetdsouza/zoxide),
written in [Blood](https://github.com/anomalyco/blood).

> [!WARNING]
> Early development. Blood itself is pre-alpha.

```sh
zoxblood add ~/work/brsync      # count a visit
zoxblood query brsync           # the best match
zoxblood query --list --score   # all of them
zoxblood remove ~/work/brsync
```

It reads and writes zoxide's database, so both can be used side by side.

## What differs from zoxide

- **Whole names go first.** `foo` finds `~/work/foo` before `~/work/foobar`,
  even if you visit the second more.
- **Slips are understood.** If nothing matches, `brysnc` finds `brsync` and `wsp`
  finds `workspace`. It says so when it guesses.
- **Directories below the current one count**, also if you've never been there.
  `src lib` leads to `./src/lib`.
- **Visits aren't lost** when two zoxbloods save at the same time: they wait for
  each other.
- A query only writes to the database when there are old entries to forget.

`_ZB_STRICT=1` turns the first three off.

## Build

With [Blood](https://github.com/anomalyco/blood) 0.0.25:

```sh
blood build --release zoxblood.main -o build/zoxblood
```

zoxblood is an independent port. It isn't affiliated with zoxide or its author.

## License

MIT, as zoxide. See [LICENSE](LICENSE).
