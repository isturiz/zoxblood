#!/usr/bin/env python3
"""Runs zoxblood as a user would, beside zoxide 0.11 and in fish.

    tests/integration.py [build/zoxblood] [--seed N] [--rounds N]

Everything happens in a temporary directory, with a database of its own.
"""
import argparse, concurrent.futures, difflib, itertools, os, random, re, shutil, struct, subprocess, sys, tempfile, time

NAMES = ["foo", "bar", "baz", "Foo Bar", "foobar", "src", "lib", "żółw", "ŻÓŁW2", "a", "ab", "x-y", "node_modules"]
WINDOWS = os.name == "nt"
WORDS = ["foo", "FO", "bar", "ba", "src", "/", "a", "foo/b", "żół", "o b", "zzz", "", "x-y", "/src"] + (["\\", "foo\\b", "\\src"] if WINDOWS else [])


class Box:
    """A home, some directories and the environment both programs run in."""

    def __init__(self, root, rng):
        self.root, self.dirs = os.path.realpath(root), []
        for _ in range(40):
            path = os.path.join(self.root, "w", *(rng.choice(NAMES) for _ in range(rng.randrange(1, 5))))
            os.makedirs(path, exist_ok=True)
            self.dirs.append(path)
        os.makedirs(self.root + "/bin")
        self.env = {"HOME": self.root, "PATH": f"{self.root}/bin:/usr/bin:/bin", "TERM": "xterm", "LC_ALL": "en_US.UTF-8"}
        # Windows says where the home directory is without looking at the environment, so it stays.
        if WINDOWS: self.env = {**os.environ, "PATH": f"{self.root}/bin;{os.environ['PATH']}"}

    def run(self, program, *args, data="data", cwd=None, **env):
        env = {**self.env, "_ZO_DATA_DIR": f"{self.root}/{data}", **env}
        p = subprocess.run([program, *args], env=env, cwd=cwd or self.root, capture_output=True, timeout=20)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def database(self, data):
        with open(f"{self.root}/{data}/db.txt", encoding="utf-8", newline="") as f:
            return f.read()

    def fill(self, text):
        for data in ("ours", "theirs"):
            shutil.rmtree(f"{self.root}/{data}", ignore_errors=True)
            os.makedirs(f"{self.root}/{data}")
            with open(f"{self.root}/{data}/db.txt", "w", encoding="utf-8", newline="") as f:
                f.write(text)


def renamed(text): return text.replace("zoxide", "zoxblood")


def lines(text):
    """The entries without their times, which may differ by a second, and without their order."""
    return sorted(line.split("\t", 1)[1] for line in text.splitlines())


def check(name, ok, detail=""):
    check.failed += not ok
    check.passed += ok
    if not ok:
        print(f"FAIL {name}\n{detail}")


check.passed = check.failed = 0


def against_zoxide(box, ours, theirs, rng, rounds):
    now = int(time.time())
    for n in range(rounds):
        # Distinct scores: zoxide's order of equal ones depends on its sort.
        ranks = rng.sample(range(1, 90000), 60)
        paths = list(dict.fromkeys(box.dirs + [d + "/gone" for d in box.dirs]))[: len(ranks)]
        ages = [rng.choice([10, 7200, 200000, 9000000]) for _ in paths]
        box.fill("".join(f"{now - a:010}\t{r / 7:010.2f}\t{p}\n" for p, r, a in zip(paths, ranks, ages)))
        words = [rng.choice(WORDS) for _ in range(rng.randrange(0, 4))]
        some = rng.choice(box.dirs)
        flags = [f for f in ("--all", "--score") if rng.random() < 0.3] + rng.choice([[], ["--list"], ["--list"]])
        flags += rng.choice([[], ["--exclude", some], ["--base-dir", os.path.dirname(some)]])
        env = rng.choice([{}, {"_ZO_EXCLUDE_DIRS": rng.choice(["*/foo", f"{box.root}/w/**/src", "*[a-c]", f"*/f?o{os.pathsep}*/lib*", ""])}])
        command = rng.choice([["query", *flags, "--", *words]] * 4 + [["add", some, f"--score={rng.choice([1, 2.5, -3])}"], ["add", box.dirs[0], some],
                              ["remove", rng.choice(paths)], ["remove", "/nope"], ["add", "/nope"]])
        if command[0] == "add": env["_ZO_MAXAGE"] = rng.choice(["10000", "50000", "4000000000"])
        a = box.run(ours, *command, data="ours", _ZB_STRICT="1", **env)
        b = box.run(theirs, *command, data="theirs", **env)
        same = a[:2] == b[:2] and bool(a[2]) == bool(b[2]) and lines(box.database("ours")) == lines(box.database("theirs"))
        check(f"round {n}", same, f"  {command} {env}\n  ours   {a}\n  theirs {b}")


SHELLS = "bash elvish fish nushell posix powershell tcsh xonsh zsh ksh".split()


def setups():
    """Every way to run `init`: its options and the variables it looks at."""
    for shell, cmd, hook, echo, resolve in itertools.product(SHELLS, ([], ["--cmd", "j"], ["--no-cmd"]), ("none", "prompt", "pwd"), "01", "01"):
        yield ["init", shell, "--hook", hook, *cmd], {"_ZO_ECHO": echo, "_ZO_RESOLVE_SYMLINKS": resolve}


def scripts(box, ours, theirs):
    for args, env in setups():
        a, b = box.run(ours, *args, **env), box.run(theirs, *args, **env)
        want = b[1].replace("ajeetdsouza/zoxide", "isturiz/zoxblood").replace("zoxide", "zoxblood").replace("Zoxide", "Zoxblood")
        diff = "\n".join(list(difflib.unified_diff(want.splitlines(), a[1].splitlines(), "zoxide", "zoxblood", lineterm="", n=1))[:12])
        check(f"{args} {env}", (a[0], a[1]) == (0, want), diff or repr((a[1][-80:], want[-80:])))


def at_once(box, ours):
    with concurrent.futures.ThreadPoolExecutor(32) as pool:
        list(pool.map(lambda _: box.run(ours, "add", box.dirs[0], data="crowd"), range(150)))
    check("150 visits at once", box.database("crowd").split("\t")[1] == "0000150.00", box.database("crowd"))


def file_details(box, ours):
    box.fill("")
    real, link = f"{box.root}/real.txt", f"{box.root}/ours/db.txt"
    os.rename(link, real)
    os.symlink(real, link)
    os.chmod(real, 0o600)
    box.run(ours, "add", box.dirs[0], data="ours")
    check("a symlinked database stays one", os.path.islink(link) and box.dirs[0] in open(real, encoding="utf-8").read())
    check("the file keeps its permissions", os.stat(real).st_mode & 0o777 == 0o600, oct(os.stat(real).st_mode))
    with open(real, "a") as f: f.write("nonsense\n")
    before = open(real).read()
    code, _, err = box.run(ours, "add", box.dirs[0], data="ours")
    check("a damaged file is left alone", code == 1 and "line 2" in err and open(real).read() == before, err)


def an_older_zoxide(box, ours, theirs):
    now, dirs = int(time.time()), [(box.dirs[0], 12.5), (box.dirs[1], 3.0)]
    old = struct.pack("<IQ", 3, len(dirs))
    for path, rank in dirs: old += struct.pack("<Q", len(path.encode())) + path.encode() + struct.pack("<dQ", rank, now)
    for data in ("old-ours", "old-theirs"):
        os.makedirs(f"{box.root}/{data}")
        with open(f"{box.root}/{data}/db.zo", "wb") as f: f.write(old)
    def both(*args):
        x = box.run(ours, *args, data="old-ours")
        y = box.run(theirs, *args, data="old-theirs") if theirs else None
        return x, y and (y[0], y[1], renamed(y[2]).replace("old-theirs", "old-ours"))

    a, b = both("query", "-ls")
    check("the old format is read", a[:2] == (0, f"  50.0 {dirs[0][0]}\n  12.0 {dirs[1][0]}\n") and "migrating" in a[2], a)
    if theirs: check("as zoxide does", a == b, f"  {a}\n  {b}")
    check("and converted", os.listdir(f"{box.root}/old-ours") != [] and not os.path.exists(f"{box.root}/old-ours/db.zo") and
          lines(box.database("old-ours")) == lines(f"0\t0000012.50\t{dirs[0][0]}\n0\t0000003.00\t{dirs[1][0]}\n"))
    for data in ("old-ours", "old-theirs"):
        with open(f"{box.root}/{data}/db.zo", "wb") as f: f.write(old[:-3])
        if os.path.exists(f"{box.root}/{data}/db.txt"): os.remove(f"{box.root}/{data}/db.txt")
    a, b = both("add", box.dirs[0])
    check("a damaged one stays", a[0] == 1 and "corrupted data" in a[2] and os.listdir(f"{box.root}/old-ours").count("db.txt") == 0 and os.path.exists(f"{box.root}/old-ours/db.zo"), a)


def complaints(box, ours, theirs):
    """What goes wrong is said in the same words."""
    d, whole = box.dirs[0], "1\t1\t%s\n" % box.dirs[0]
    wrong = ["x\t1\t/a\n1\tx\t/a\n1\tnan\t/a\n1\t1\n99999999999999999999\t1\t/a\n", "".join(f"bad {i}\n" for i in range(12))]
    cases = [("", ["query"], {}), ("", ["query", "nope"], {}), (whole, ["query", "--exclude", d], {}), ("", ["query"], {"_ZO_DATA_DIR": "rel"})]
    cases += [("", ["query"], {"_ZO_EXCLUDE_DIRS": glob}) for glob in ("[", "/a/***", "/ż**", "/b/**c", "/a/[]", "*****")]
    cases += [("", ["add", d], {"_ZO_MAXAGE": age}) for age in ("x", "", "99999999999", "-1", "1.5", "+", " 1")] + [(text, ["query"], {}) for text in wrong]
    cases += [("", [verb, path], {}) for verb in ("add", "remove") for path in ("nope", "/nope")] + [("", ["add", "/nope"], {"_ZO_RESOLVE_SYMLINKS": "1"})]
    cases += [("", ["import", tool], {}) for tool in ("z", "autojump", "fasd", "z.lua", "zsh-z", "atuin")] + [(whole, ["import", "z"], {})]
    cases += [("", ["query", "-i"], {}), ("", ["edit"], {}), ("", ["edit", "increment", "/nope"], {})]
    for text, args, env in cases:
        box.fill(text)
        a, b = box.run(ours, *args, **{"data": "ours", "_ZB_STRICT": "1", **env}), box.run(theirs, *args, **{"data": "theirs", **env})
        said = renamed(b[2]).replace("/theirs/", "/ours/")
        check(f"complaint of {args} {env}", a == (b[0], b[1], said), f"  {a}\n  {(b[0], b[1], said)}")


def fake_program(box, name, script):
    with open(f"{box.root}/bin/{name}", "w") as f: f.write("#!/bin/sh\n" + script)
    os.chmod(f"{box.root}/bin/{name}", 0o755)


def imports(box, ours, theirs):
    home, a, b = f"{box.root}/old home", box.dirs[0], box.dirs[1]
    z = f"{a}|12.5|1700000000\n{b}|3|1700000001\n\n{a}|1e1|1600000000\r\n/with|a bar|2|5\nrelative/dir|1|5\n/bad|x|5\n/bad|1|-5\nnothing\n".encode() + b"/\xff|1|5\n" + f"{home}|9|9\n/last|1|7".encode()
    autojump = f"10.0\t{a}\n0.5\t{b}\r\n\nx\t/bad\nnothing\n1\trelative\n30\t{a}\n".encode()
    atuin = b"\0".join([f"2024-05-06 07:08:09\t{a}".encode(), f"2024-05-06 07:08:10\t{a}".encode(), b"", f"2023-01-02 03:04:05\t{b}".encode(),
                        f"2024-05-07 00:00:00\t{a}".encode(), b"yesterday\t/bad", b"nothing", b"2024-13-01 00:00:00\t/bad", b"2024-01-01 00:00:00\trelative", b""])
    local = ".local/share" if sys.platform == "linux" else "Library"
    cases = [
        ("z", z, ".z", {}), ("z", z, "elsewhere", {"_Z_DATA": f"{home}/elsewhere"}), ("z", z, ".z", {"_Z_DATA": ""}),
        ("fasd", z, ".fasd", {}), ("fasd", z, "f", {"_FASD_DATA": f"{home}/f"}),
        ("zsh-z", z, ".z", {}), ("zsh-z", z, "a", {"ZSHZ_DATA": f"{home}/a", "_Z_DATA": f"{home}/b"}), ("zsh-z", z, "b", {"_Z_DATA": f"{home}/b"}),
        ("z.lua", z, ".zlua", {}), ("z.lua", z, "l", {"_ZL_DATA": f"{home}/l"}), ("z.lua", z, ".zlua", {"_ZL_DATA": "C:\\zlua"}),
        ("z.lua", z, ".local/share/zlua/zlua.txt", {}), ("z.lua", z, "x/zlua/zlua.txt", {"XDG_DATA_HOME": f"{home}/x"}),
        ("autojump", autojump, f"{local}/autojump/autojump.txt", {}), ("atuin", atuin, "atuin", {}),
        ("z", b"", "empty", {"_Z_DATA": f"{home}/empty"}), ("z", b"", ".z", {}), ("z", z, "missing", {}), ("autojump", z, "missing", {}), ("z.lua", z, "missing", {}),
    ]
    if sys.platform == "linux": cases.append(("autojump", autojump, "x/autojump/autojump.txt", {"XDG_DATA_HOME": f"{home}/x"}))
    if WINDOWS:
        cases = [c for c in cases if c[3] and any(c[3].values()) and "XDG_DATA_HOME" not in c[3] and c[3] != {"_ZL_DATA": "C:\\zlua"}]
        cases.append(("autojump", autojump, "autojump/autojump.txt", {"APPDATA": home}))
    now = int(time.time())
    for n, (source, text, where, env) in enumerate(cases):
        for filled, args in ((False, []), (True, []), (True, ["--merge"])):
            shutil.rmtree(home, ignore_errors=True)
            os.makedirs(os.path.dirname(f"{home}/{where}"))
            with open(f"{home}/{where}", "wb") as f: f.write(text)
            if not WINDOWS: fake_program(box, "atuin", f'[ "$*" = "history list --format={{time}}\t{{directory}} --print0 --tz=utc" ] && cat "{home}/atuin"')
            box.fill(f"{now:010}\t{4:010.2f}\t{a}\n" if filled else "")
            # The flag may stand on either side.
            command = ["import", *args, source] if n % 2 else ["import", source, *args]
            x = box.run(ours, *command, data="ours", HOME=home, **env)
            y = box.run(theirs, *command, data="theirs", HOME=home, **env)
            where_said = [[re.split(r": ", line)[0] for line in out[2].splitlines()] for out in (x, y)] if y[0] == 0 else [0, 0]
            same = x[0] == y[0] and where_said[0] == where_said[1] and sorted(box.database("ours").splitlines()) == sorted(box.database("theirs").splitlines())
            check(f"import {source} from {where}, {args}, {'filled' if filled else 'empty'}", same,
                  f"  ours   {x}\n{box.database('ours')}\n  theirs {y}\n{box.database('theirs')}")
    if not WINDOWS: os.remove(box.root + "/bin/atuin")
    box.fill("")
    check("no atuin", box.run(ours, "import", "atuin", data="ours")[0] == 1 == box.run(theirs, "import", "atuin", data="theirs")[0])


def editing(box, ours, theirs):
    now, d = int(time.time()), box.dirs
    text = "".join(f"{now - 10 * i:010}\t{r:010.2f}\t{p}\n" for i, (p, r) in enumerate([(d[0], 5), (d[1], 0.5), (d[2], 9), ("/gone", 2), (box.root, 3)]))
    steps = [["reload"], ["increment", d[1]], ["decrement", d[1]], ["decrement", d[1]], ["delete", "/gone"], ["delete", "/gone"], ["increment", "/gone"],
             ["increment", d[5]], ["increment", box.root], ["increment", "relative"], ["reload"]]
    box.fill(text)
    if not WINDOWS:
        fake_program(box, "fzf", 'printf "%s\n" "$@" "$CLICOLOR$CLICOLOR_FORCE$SHELL"; cat; exit 130')
        outs = [box.run(p, "edit", data=data) for p, data in ((ours, "ours"), (theirs, "theirs"))]
        check("edit leaves quietly and sorts the file", outs[0] == outs[1] == (130, "", "") and box.database("ours") == box.database("theirs"), outs)
    for step in steps:
        a, b = box.run(ours, "edit", *step, data="ours"), box.run(theirs, "edit", *step, data="theirs")
        check(f"edit {step}", a[:2] == b[:2] and lines(box.database("ours")) == lines(box.database("theirs")), f"  {a}\n  {b}")
    if WINDOWS: return
    for command in (["edit"], ["query", "-i"], ["query", "-i", "nothing"]):
        box.fill(text)
        for name, end in (("chosen", "0"), ("failed", "2"), ("killed", "143"), ("odd", "77")):
            fake_program(box, "fzf", f'printf "%s\n" "$@" "$CLICOLOR$CLICOLOR_FORCE$SHELL$FZF_DEFAULT_OPTS" > "$HOME/$_ZO_DATA_DIR_NAME"; cat | tr "\\0" "\\n"; exit {end}')
            for env in ({}, {"_ZO_FZF_OPTS": "--mine"}):
                a = box.run(ours, *command, data="ours", _ZO_DATA_DIR_NAME="a", _ZB_STRICT="1", **env)
                b = box.run(theirs, *command, data="theirs", _ZO_DATA_DIR_NAME="b", **env)
                args = [open(f"{box.root}/{f}").read() for f in "ab"]
                check(f"{command} {name} {env}", a[:2] == b[:2] and a[2] == renamed(b[2]) and args[0] == renamed(args[1]), f"  {a}\n  {b}\n{args[0]}\n{args[1]}")
    os.remove(box.root + "/bin/fzf")


def choosing(box, ours):
    def fake(script): fake_program(box, "fzf", script)

    box.run(ours, "add", box.dirs[0], data="pick")
    fake('printf "%s\\n" "$@" > "$HOME/args"; tr "\\0" "\\n"')
    check("the choice is printed", box.run(ours, "query", "-i", data="pick")[:2] == (0, box.dirs[0] + "\n"))
    check("fzf gets its options", "--read0" in open(box.root + "/args").read())
    check("the choice with its score", box.run(ours, "query", "-is", data="pick")[1] == f"   4.0\t{box.dirs[0]}\n")
    fake('echo "$FZF_DEFAULT_OPTS" > "$HOME/args"; exit 130')
    check("leaving fzf is quiet", box.run(ours, "query", "-i", data="pick", _ZO_FZF_OPTS="--mine") == (130, "", ""))
    check("the user's options for fzf", open(box.root + "/args").read() == "--mine\n")
    fake("exit 1")
    check("nothing to choose", box.run(ours, "query", "-i", data="pick")[0] == 1)
    os.remove(box.root + "/bin/fzf")
    check("no fzf", "could not find fzf" in box.run(ours, "query", "-i", data="pick")[2])


def never_visited(box, ours):
    """Directories below those in the database, for someone who's somewhere else."""
    top = os.path.join(box.root, "n")
    path = lambda *names: os.path.join(top, *names)
    for names in (("most", "docs"), ("most", "web-mcp"), ("less", "docs"), ("less", "mail-mcp"), ("less", "chaos-lab", "deeper"), ("less", ".hidden-one")): os.makedirs(path(*names))
    box.run(ours, "add", "--score", "9", path("most"), data="near")
    box.run(ours, "add", path("less"), data="near")
    before = box.database("near")

    def query(*args, **env): return box.run(ours, "query", *args, data="near", **env)

    for words, want in ((["docs"], path("most", "docs")), (["chaos"], path("less", "chaos-lab")), (["less", "MCP"], path("less", "mail-mcp"))):
        code, out, err = query(*words)
        check(f"{words} was never visited", (code, out) == (0, want + "\n") and want in err, f"  {code} {out} {err}")
    for words in (["mcp"], ["deeper"], ["hidden-one"]):
        code, out, err = query(*words)
        check(f"{words} isn't an answer", code == 1 and not out and "no match found" in err, f"  {code} {out} {err}")
    check("never visited, in a directory", query("--base-dir", path("less"), "docs")[1] == path("less", "docs") + "\n")
    check("never visited, and left out", query("docs", _ZO_EXCLUDE_DIRS=path("most"))[1] == path("less", "docs") + "\n")
    check("never visited, as zoxide", query("docs", _ZB_STRICT="1")[0] == 1)
    check("never visited isn't in the list", query("--list", "docs")[:2] == (0, ""))
    check("a search for what was never visited saves nothing", box.database("near") == before)


def in_shell(box, name, program):
    """A session in a shell: visits, z with one and more keywords, z - and zi."""
    f, tmp = os.path.join(box.root, "f"), f"{box.root}/script"
    init = box.run(box.root + ("/bin/zoxblood.exe" if WINDOWS else "/bin/zoxblood"), "init", name, *(["--hook", "prompt"] if name == "posix" else []))[1]
    with open(tmp, "w", encoding="utf-8") as file: file.write(init)
    say = {"tcsh": 'echo "@$cwd"', "elvish": "echo '@'$pwd", "nushell": 'print $"@($env.PWD)"', "powershell": 'Write-Output "@$PWD"', "xonsh": 'print("@" + $PWD)'}
    # What changes the directory, and what each of its lines needs after it.
    z, zi, visit, after = "z", "zi", "cd '{}'", ""
    argv, stdin, start = [program, "-i"], True, {"tcsh": f"source {tmp}"}.get(name, f". {tmp}")
    if name == "bash": argv = [program, "--norc", "--noprofile", "-i"]
    if name == "zsh": argv = [program, "-f", "-i"]
    if name == "tcsh":
        # Its aliases with an `if` need input that can go back, and then there's no prompt for the hook.
        argv, stdin, after = [program, "-f"], False, "__zoxblood_hook"
    if name == "elvish":
        # Its editor, and the names it would add, are only there at a terminal.
        start = "\n".join(line for line in init.splitlines() if "edit:" not in line)
        argv, stdin, z, zi = [program, "-norc", "-c"], False, "__zoxblood_z", "__zoxblood_zi"
    if name == "nushell":
        # Hooks only run at its prompt.
        argv, stdin, start, visit = [program, "--no-config-file", "-c"], False, f"source {tmp}", "cd '{0}'; ^zoxblood add '{0}'"
    if name == "powershell":
        argv, stdin, start, after = [program, "-NoProfile", "-NonInteractive", "-Command"], False, f"Invoke-Expression (Get-Content -Raw {tmp})", "$null = prompt"
    if name == "xonsh": argv, stdin, start = [program, "--no-rc", "-c"], False, f"execx(open('{tmp}').read(), 'exec', __xonsh__.ctx, filename='zoxblood')"
    steps = [visit.format(f"{f}/brsync"), visit.format(f"{f}/with space"), visit.format("/"), f"{z} brsync", "@", f"{z} wi spa", "@", f"{z} -", "@", f"{zi} brsync", "@"]
    # There's no fzf to choose with.
    if WINDOWS: steps = steps[:-2]
    # The PowerShell that comes with Windows has no `cd -`.
    old = name == "powershell" and "WindowsPowerShell" in program
    if old: steps = steps[:-2]
    code = "\n".join([start] + [line for step in steps for line in (say.get(name, 'echo "@$PWD"') if step == "@" else step, after) if line]) + "\n"
    if name == "tcsh":
        with open(tmp + ".in", "w") as file: file.write(code)
        code = tmp + ".in"
    data = f"in-{name}-{os.path.basename(program)}"
    env = {**box.env, "_ZO_DATA_DIR": f"{box.root}/{data}", "_ZO_DOCTOR": "0", "XDG_CONFIG_HOME": box.root, "XDG_DATA_HOME": box.root, "XONSH_DATA_DIR": box.root}
    if WINDOWS: env = {**box.env, "_ZO_DATA_DIR": f"{box.root}/{data}"}
    p = subprocess.run(argv + ([] if stdin else [code]), input=code if stdin else None, env=env, cwd=box.root, capture_output=True, encoding="utf-8", timeout=90)
    # A prompt may stand before the answer.
    went = [line[line.index("@" + f) + 1:] for line in p.stdout.splitlines() if "@" + f in line and "echo" not in line]
    want = [os.path.join(f, d) for d in ("brsync", "with space", "brsync", "brsync")][: 2 if old else 3 if WINDOWS else 4]
    check(f"a session in {name} ({program})", went == want, f"  {went}\n  {p.stdout[-1500:]}\n  {p.stderr[-1500:]}")
    known = box.database(data) if os.path.exists(f"{box.root}/{data}/db.txt") else ""
    check(f"visits in {name} ({program})", all(f"\t{os.path.join(f, d)}\n" in known for d in ("with space", "brsync")), known)


def type_in(argv, env, keys, wait=1.0):
    """Runs a program in a terminal that answers what shells ask of one, and types `keys`."""
    import fcntl, pty, select, struct, termios
    pid, fd = pty.fork()
    if pid == 0: os.execve(argv[0], argv, env)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 200, 0, 0))
    answers = {b"\x1b[6n": b"\x1b[1;1R", b"\x1b[5n": b"\x1b[0n", b"\x1b[c": b"\x1b[?62;c", b"\x1b[0c": b"\x1b[?62;c"}
    seen = b""

    def read(seconds):
        nonlocal seen
        end = time.time() + seconds
        while time.time() < end:
            if not select.select([fd], [], [], 0.05)[0]: continue
            try: new = os.read(fd, 65536)
            except OSError: return
            seen += new
            for question, answer in answers.items():
                for _ in range(new.count(question)): os.write(fd, answer)

    read(3 * wait)
    for key in keys:
        try: os.write(fd, key.encode())
        except OSError: break
        read(wait)
    os.close(fd)
    try: os.kill(pid, 9)
    except ProcessLookupError: pass
    os.waitpid(pid, 0)
    return seen.decode(errors="replace")


def at_terminal(box):
    """What only works at a prompt: hooks, and completions with tab."""
    f = f"{box.root}/f"
    fake_program(box, "fzf", "tr '\\0' '\\n' | head -n 1")
    init = {name: box.run(box.root + "/bin/zoxblood", "init", name)[1] for name in ("bash", "elvish", "fish", "nushell", "zsh")}
    rc = {"bash": "", "zsh": "autoload -Uz compinit; compinit -u\n", "fish": "", "elvish": "", "nushell": ""}
    for shell, program in {"bash": "bash", "zsh": "zsh", "fish": "fish", "elvish": "elvish", "nushell": "nu"}.items():
        found, home, out = shutil.which(program), f"{box.root}/home-{shell}", f"{box.root}/out-{shell}"
        if not found: continue
        os.makedirs(home)
        with open(home + "/.zshrc", "w") as file: file.write(rc[shell] + init[shell])
        argv = {"bash": ["--noprofile", "--rcfile", home + "/.zshrc", "-i"], "zsh": ["-i"], "fish": ["-C", f"source {home}/.zshrc"],
                "elvish": ["-rc", home + "/.zshrc"], "nushell": ["--config", home + "/.zshrc"]}[shell]
        data = f"at-{shell}"
        env = {**box.env, "HOME": home, "_ZO_DATA_DIR": f"{box.root}/{data}", "XDG_CONFIG_HOME": home, "XDG_DATA_HOME": home, "XDG_STATE_HOME": home, "XDG_CACHE_HOME": home}
        save = {"elvish": f"echo $pwd >> {out}\r", "nushell": f'$"($env.PWD)(char nl)" | save --append {out}\r'}.get(shell, f"pwd >> {out}\r")
        # Two visits, a jump, and then a completion: with fzf where zoxide has that, of a path where not.
        tab = [f"z {f}/carm", "\t", "\r"] if shell in ("elvish", "nushell") else ["z wi ", "\t"]
        seen = type_in([found, *argv], env, [f"cd {f}/brsync\r", f"cd '{f}/with space'\r", "cd /\r", "z brsync\r", save, *tab, save, save])
        known = box.database(data) if os.path.exists(f"{box.root}/{data}/db.txt") else ""
        check(f"the hook at a prompt of {shell}", f"\t{f}/with space\n" in known, f"{known}\n{seen[-1500:]}")
        # As in zoxide, bash only completes from 4.4 on.
        if shell == "bash" and subprocess.run([found, "-c", "echo $BASH_VERSINFO"], capture_output=True, text=True).stdout.strip() < "4": continue
        went = open(out).read().splitlines() if os.path.exists(out) else []
        want = f"{f}/carmine" if shell in ("elvish", "nushell") else f"{f}/with space"
        check(f"z and tab at a prompt of {shell}", went[:1] == [f"{f}/brsync"] and want in went[1:], f"  {went}\n{seen[-2500:]!r}")
    os.remove(box.root + "/bin/fzf")


def in_shells(box):
    fake_program(box, "fzf", "tr '\\0' '\\n' | head -n 1")
    for name, programs in {"bash": ["bash"], "zsh": ["zsh"], "posix": ["dash", "ksh", "busybox"], "tcsh": ["tcsh"], "elvish": ["elvish"],
                           "nushell": ["nu"], "powershell": ["pwsh"], "xonsh": ["xonsh"]}.items():
        for program in programs:
            found = shutil.which(program)
            if program == "busybox" and found:
                os.symlink(found, box.root + "/bin/ash")
                found = box.root + "/bin/ash"
            if found: in_shell(box, name, found)
            else: print(f"skipped: no {program}")
    os.remove(box.root + "/bin/fzf")


def completions(fish):
    """The options that `--help` names are the ones that fish completes."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    for command in ("add", "edit", "import", "init", "query", "remove"):
        out = subprocess.run([fish, "--no-config", "-c", f"source {here}/contrib/completions/zoxblood.fish; complete -C 'zoxblood {command} --'"], capture_output=True, text=True).stdout
        ours = subprocess.run([os.path.join(here, "build/zoxblood"), command, "--help"], capture_output=True, text=True).stdout
        have, want = set(re.findall(r"^--[a-z-]+", out, re.M)), set(re.findall(r"--[a-z-]+", ours)) - {"--help-all", "--no-aliases"}  # the last is an old name
        check(f"completions of {command}", want <= have, f"  {have}\n  {want}")


def in_fish(box, ours, fish):

    def session(script, init="zoxblood init fish | source", options=(), **env):
        code = f"{init}\ncd {box.root}/f\n{script}"
        return box.run(fish, *options, "-c", code, data="fish", XDG_CONFIG_HOME=box.root, XDG_DATA_HOME=box.root, **env)

    def ends(name, script, where, **more):
        code, out, err = session(script + "\npwd", **more)
        check(name, out.splitlines()[-1:] == [f"{box.root}/{where}"], f"  {code} {out} {err}")

    session("for d in brsync brsync-old brsync-old carmine 'with space'; cd $d; cd ..; end")
    check("the hook counts visits", f"\t{box.root}/f/with space\n" in box.database("fish"), box.database("fish"))
    ends("z takes a whole name", "cd /; z brsync", "f/brsync")
    ends("z understands a slip", "cd /; z brysnc", "f/brsync")
    ends("z finds spaces", "cd /; z wi spa", "f/with space")
    ends("z finds what was never visited", "cd /; z unsee", "f/carmine/unseen")
    ends("z looks below", "cd carmine; z sr", "f/carmine/src")
    ends("z - goes back", "cd carmine; cd ..; z -", "f/carmine")
    ends("z takes a path", "z carmine/src", "f/carmine/src")
    ends("another name", "cd /; j brsync", "f/brsync", init="zoxblood init --cmd j fish | source")
    ends("instead of cd", "cd /; cd brsync-o", "f/brsync-old", init="zoxblood init --cmd cd fish | source")
    code, _, err = session("cd /; z nothinglikeit")
    check("no match is an error", code == 1 and "no match found" in err, err)
    before = box.database("fish")
    session("cd carmine", init="zoxblood init --hook none fish | source")
    session("cd carmine", options=["--private"])
    check("no hook or a private session, no visits", box.database("fish") == before)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("binary", nargs="?", default="build/zoxblood")
    p.add_argument("--zoxide", default=shutil.which("zoxide"))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--rounds", type=int, default=400)
    o = p.parse_args()
    ours, fish, rng = os.path.abspath(o.binary), shutil.which("fish"), random.Random(o.seed)
    with tempfile.TemporaryDirectory() as root:
        box = Box(root, rng)
        if o.zoxide:
            against_zoxide(box, ours, o.zoxide, rng, o.rounds)
            scripts(box, ours, o.zoxide)
            imports(box, ours, o.zoxide)
            if not WINDOWS: complaints(box, ours, o.zoxide)
            editing(box, ours, o.zoxide)
        else: print("skipped: no zoxide to compare with")
        at_once(box, ours)
        an_older_zoxide(box, ours, o.zoxide)
        never_visited(box, ours)
        if WINDOWS:
            for d in ("f/brsync", "f/with space"): os.makedirs(f"{box.root}/{d}")
            shutil.copy(ours, box.root + "/bin/zoxblood.exe")
            for program in ("pwsh", "powershell"): in_shell(box, "powershell", shutil.which(program))
            return finish()
        file_details(box, ours)
        choosing(box, ours)
        os.symlink(ours, box.root + "/bin/zoxblood")
        for d in ("f/brsync", "f/brsync-old", "f/carmine/src", "f/carmine/unseen", "f/with space"): os.makedirs(f"{box.root}/{d}")
        in_shells(box)
        at_terminal(box)
        if fish:
            in_fish(box, ours, fish)
            completions(fish)
        else: print("skipped: no fish")
    finish()


def finish():
    print(f"{check.passed} passed, {check.failed} failed")
    sys.exit(check.failed > 0)


if __name__ == "__main__":
    main()
