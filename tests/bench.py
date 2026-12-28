#!/usr/bin/env python3
"""Times zoxblood against zoxide on databases of 100 and 10,000 directories.

    tests/bench.py [build/zoxblood] [--runs N]

The two take turns, so that a busy machine slows both. Prints medians.
"""
import argparse, os, random, shutil, statistics, sys, tempfile, time

PARTS = "api app assets blog build client code config core data docs lib notes server site src test web".split()


def once(argv, env):
    start = time.perf_counter()
    pid = os.posix_spawn(argv[0], argv, env, file_actions=[(os.POSIX_SPAWN_OPEN, 1, "/dev/null", os.O_WRONLY, 0)])
    _, status, usage = os.wait4(pid, 0)
    if status: sys.exit(f"{argv} failed")
    return (time.perf_counter() - start) * 1000, usage.ru_maxrss / (1 << 20 if sys.platform == "darwin" else 1 << 10)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("binary", nargs="?", default="build/zoxblood")
    p.add_argument("--runs", type=int, default=200)
    o = p.parse_args()
    programs = {"zoxide": os.path.realpath(shutil.which("zoxide")), "zoxblood": os.path.abspath(o.binary)}
    print("| Command | Directories | zoxide | zoxblood |\n|---|---:|---:|---:|")
    with tempfile.TemporaryDirectory() as root:
        root, rng, memory = os.path.realpath(root), random.Random(1), {}
        for size in (100, 10000):
            text, now = "", int(time.time())
            for i in range(size):
                path = "/".join([root, "w", *rng.choices(PARTS, k=rng.randrange(1, 5)), f"{rng.choice(PARTS) if i else 'src'}{i}"])
                if i % 10 == 0: os.makedirs(path)
                text += f"{now - rng.randrange(10**6):010}\t{rng.random() * 100 + 1:010.2f}\t{path}\n"
            for name, args in {"add": ["add", root], "query": ["query", "src"], "query --list": ["query", "--list", "src"]}.items():
                times = {k: [] for k in programs}
                for _ in range(o.runs):
                    for k, program in programs.items():
                        data = f"{root}/{k}"
                        os.makedirs(data, exist_ok=True)
                        with open(f"{data}/db.txt", "w") as f: f.write(text)
                        env = {"HOME": "/nowhere", "PATH": "/usr/bin:/bin", "_ZO_DATA_DIR": data, "_ZO_MAXAGE": "4000000000"}
                        ms, mib = once([program, *args], env)
                        times[k].append(ms)
                        memory[k] = max(memory.get(k, 0), mib)
                print(f"| `{name}` | {size:,} | {statistics.median(times['zoxide']):.1f} ms | {statistics.median(times['zoxblood']):.1f} ms |")
        print(f"\nMost memory: zoxide {memory['zoxide']:.1f} MiB, zoxblood {memory['zoxblood']:.1f} MiB")
        print("Binary: " + ", ".join(f"{k} {os.path.getsize(v) / 1e6:.2f} MB" for k, v in programs.items()))


if __name__ == "__main__":
    main()
