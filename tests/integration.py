#!/usr/bin/env python3
"""Runs zoxblood as a user would, beside zoxide 0.11 and in fish.

    tests/integration.py [build/zoxblood] [--seed N] [--rounds N]

Everything happens in a temporary directory, with a database of its own.
"""
import argparse, concurrent.futures, difflib, itertools, os, random, shutil, struct, subprocess, sys, tempfile, time

NAMES = ["foo", "bar", "baz", "Foo Bar", "foobar", "src", "lib", "żółw", "ŻÓŁW2", "a", "ab", "x-y", "node_modules"]
WORDS = ["foo", "FO", "bar", "ba", "src", "/", "a", "foo/b", "żół", "o b", "zzz", "", "x-y", "/src"]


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

    def run(self, program, *args, data="data", cwd=None, **env):
        env = {**self.env, "_ZO_DATA_DIR": f"{self.root}/{data}", **env}
        p = subprocess.run([program, *args], env=env, cwd=cwd or self.root, capture_output=True, timeout=20)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def database(self, data):
        with open(f"{self.root}/{data}/db.txt", encoding="utf-8") as f:
            return f.read()

    def fill(self, text):
        for data in ("ours", "theirs"):
            shutil.rmtree(f"{self.root}/{data}", ignore_errors=True)
            os.makedirs(f"{self.root}/{data}")
            with open(f"{self.root}/{data}/db.txt", "w", encoding="utf-8") as f:
                f.write(text)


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
        env = rng.choice([{}, {"_ZO_EXCLUDE_DIRS": rng.choice(["*/foo", f"{box.root}/w/**/src", "*[a-c]", "*/f?o:*/lib*", ""])}])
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
    a = box.run(ours, "query", "-ls", data="old-ours")
    check("the old format is read", a == (0, f"  50.0 {dirs[0][0]}\n  12.0 {dirs[1][0]}\n", ""), a)
    if theirs: check("as zoxide does", a[:2] == box.run(theirs, "query", "-ls", data="old-theirs")[:2])
    box.run(ours, "add", box.dirs[0], data="old-ours")
    check("a visit converts it", lines(box.database("old-ours")) == lines(f"0\t0000013.50\t{dirs[0][0]}\n0\t0000003.00\t{dirs[1][0]}\n"))
    with open(f"{box.root}/old-ours/db.zo", "wb") as f: f.write(old[:-3])
    os.remove(f"{box.root}/old-ours/db.txt")
    code, _, err = box.run(ours, "add", box.dirs[0], data="old-ours")
    check("a damaged one isn't replaced", code == 1 and "corrupted data" in err and not os.path.exists(f"{box.root}/old-ours/db.txt"), err)


def choosing(box, ours):
    def fake(script):
        with open(box.root + "/bin/fzf", "w") as f: f.write("#!/bin/sh\n" + script)
        os.chmod(box.root + "/bin/fzf", 0o755)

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


def in_fish(box, ours, fish):
    os.symlink(os.path.abspath(ours), box.root + "/bin/zoxblood")
    for d in ("f/brsync", "f/brsync-old", "f/carmine/src", "f/with space"): os.makedirs(f"{box.root}/{d}")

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
        else: print("skipped: no zoxide to compare with")
        at_once(box, ours)
        file_details(box, ours)
        an_older_zoxide(box, ours, o.zoxide)
        choosing(box, ours)
        if fish: in_fish(box, ours, fish)
        else: print("skipped: no fish")
    print(f"{check.passed} passed, {check.failed} failed")
    sys.exit(check.failed > 0)


if __name__ == "__main__":
    main()
