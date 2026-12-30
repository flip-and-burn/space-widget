#!/usr/bin/env python3
"""Find exact duplicate files anywhere, then ask before shredding the extras.

  shred-duplicates.py                  pick a drive or type a folder
  shred-duplicates.py FOLDER           check that folder or drive
  shred-duplicates.py FOLDER FOLDER2   look for copies across several places
  shred-duplicates.py FOLDER --preview only list them, never offer to shred
  shred-duplicates.py FOLDER --all     also check the places normally left alone

One copy of everything is always kept. Nothing is shredded until you type shred.
Shredding uses BleachBit and is permanent: there is no undo.

Files count as duplicates only if every byte is the same. Names don't matter.
Normally left alone: hidden files, and anything inside backups, account
downloads, and program or project folders, where copies are usually on purpose.
It keeps no list of your files.
"""
import argparse
import filecmp
import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

BATCH = 50       # files per BleachBit run
SHOW = 20        # sets of duplicates listed before you ask for more
START = 1 << 16  # bytes compared before reading a whole file

LEAVE_WORDS = re.compile(r"backup|takeout|itunes", re.I)
APP_FILES = {".git", "package.json", "pyproject.toml", "cargo.toml", "metadata.db"}
APP_TYPES = (".dll", ".so", ".sys", ".jar")
COPY_MARK = re.compile(r"\(\d+\)|\bcopy\b", re.I)
ALWAYS_SKIP = {"system volume information", "$recycle.bin", "lost+found"}
SYSTEM = [Path(p) for p in ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/opt", "/proc",
                            "/root", "/run", "/sbin", "/snap", "/srv", "/sys", "/usr", "/var")]


class Item:
    def __init__(self, path, stat):
        self.path = path
        self.stat = stat
        # Another name for the same data. Shredding one would wreck the others.
        self.linked = stat.st_nlink > 1

    def unchanged(self):
        now = os.lstat(self.path)
        return ((now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns, now.st_nlink)
                == (self.stat.st_dev, self.stat.st_ino, self.stat.st_size,
                    self.stat.st_mtime_ns, self.stat.st_nlink))


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        print()
        return ""


def progress(text):
    if sys.stderr.isatty():
        print(f"\r\033[K  {text}", end="", file=sys.stderr, flush=True)


def size_text(n):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n} bytes" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


def show(path):
    return "".join(c if c.isprintable() else "?" for c in str(path))


def pick_place():
    drives = []
    with open("/proc/mounts") as mounts:
        for line in mounts:
            where = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[1])
            if where.startswith(("/media/", "/run/media/")):
                drives.append(where)
    for n, drive in enumerate(drives, 1):
        print(f"  {n}. {show(drive)}")
    answer = ask("Type a drive's number, or a folder's path (you can drag it in): "
                 if drives else "Which folder? Type its path, or drag it in: ")
    if answer.isdigit() and 1 <= int(answer) <= len(drives):
        return drives[int(answer) - 1]
    if len(answer) > 1 and answer[0] == answer[-1] and answer[0] in "'\"":
        answer = answer[1:-1].replace("'\\''", "'")
    if not answer:
        sys.exit("Nothing picked. Nothing was changed.")
    return answer


def check_place(text):
    place = Path(text).expanduser().resolve()
    if not place.exists():
        sys.exit(f"Not found: {show(place)}")
    on_drive = place.is_relative_to("/run/media") and len(place.parts) > 4
    if place == Path("/") or (not on_drive and any(place.is_relative_to(s) for s in SYSTEM)):
        sys.exit(f"{show(place)} belongs to the system, so it won't be checked.")
    return place


def find_files(places, everything):
    """Return ([Item], folders left alone, folders and files that couldn't be read)."""
    items, seen, left_alone, unreadable = [], set(), 0, 0

    def add(path):
        nonlocal unreadable
        try:
            stat = os.lstat(path)
        except OSError:
            unreadable += 1
            return
        # st_mode check: ordinary files only, so links and devices are left out.
        if (stat.st_mode & 0o170000) != 0o100000 or not stat.st_size:
            return
        same = (stat.st_dev, stat.st_ino)
        if path in seen or (stat.st_ino and stat.st_nlink == 1 and same in seen):
            return
        seen.update((path, same))
        items.append(Item(path, stat))

    def failed(_):
        nonlocal unreadable
        unreadable += 1

    for place in places:
        if place.is_file():
            add(str(place))
            continue
        for here, folders, names in os.walk(place, onerror=failed):
            lower = {n.lower() for n in names} | {f.lower() for f in folders}
            if not everything and (lower & APP_FILES
                                   or (Path(here) != place    # one stray .jar can't hide a drive
                                       and any(n.endswith(APP_TYPES) for n in lower))):
                folders[:] = []
                left_alone += 1
                continue
            keep = []
            for name in folders:
                if name.lower() in ALWAYS_SKIP or re.match(r"\.trash", name, re.I):
                    continue
                if not everything and (name.startswith(".") or LEAVE_WORDS.search(name)):
                    left_alone += 1
                    continue
                keep.append(name)
            folders[:] = keep
            for name in names:
                if everything or not name.startswith("."):
                    add(os.path.join(here, name))
            progress(f"{len(items)} files found")
    return items, left_alone, unreadable


def fingerprint(path, limit=None):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        if limit:
            digest.update(f.read(limit))
        else:
            while block := f.read(1 << 20):
                digest.update(block)
    return digest.digest()


def keep_first(item):
    """Sort order: the file most worth keeping comes first."""
    path = Path(item.path)
    return (not item.linked, bool(COPY_MARK.search(path.stem)),
            "downloads" in (p.lower() for p in path.parts),
            item.stat.st_mtime_ns, len(item.path), item.path)


def find_duplicates(items):
    """Return ([[Item, ...]] with the copy to keep first, files that couldn't be read)."""
    unreadable = 0

    def split(groups, limit, label):
        nonlocal unreadable
        result, done = [], 0
        total = sum(map(len, groups))
        for group in groups:
            if limit is None and group[0].stat.st_size <= START:
                result.append(group)        # already read in full
                done += len(group)
                continue
            by_print = defaultdict(list)
            for item in group:
                try:
                    by_print[fingerprint(item.path, limit)].append(item)
                except OSError:
                    unreadable += 1
                done += 1
                progress(f"{label}: {done} of {total}")
            result += [g for g in by_print.values() if len(g) > 1]
        return result

    by_size = defaultdict(list)
    for item in items:
        by_size[item.stat.st_size].append(item)
    groups = [g for g in by_size.values() if len(g) > 1]
    groups = split(groups, START, "Quick check")
    groups = split(groups, None, "Full check")
    groups = [sorted(g, key=keep_first) for g in groups]
    groups = [g for g in groups if any(not i.linked for i in g[1:])]
    groups.sort(key=lambda g: -g[0].stat.st_size * (len(g) - 1))
    return groups, unreadable


def print_groups(groups):
    for n, group in enumerate(groups, 1):
        print(f"\n{n}. {size_text(group[0].stat.st_size)} each")
        print(f"   keep   {show(group[0].path)}")
        for item in group[1:]:
            print(f"   {'linked' if item.linked else 'extra '} {show(item.path)}")


def choose(groups):
    """Go through the sets one at a time. Return [(file to keep, file to shred)]."""
    pairs = []
    print("\nFor each set, type the number to keep (or several, with spaces).")
    print("Press Enter to leave a set alone. Type done to stop choosing.")
    for n, group in enumerate(groups, 1):
        print(f"\nSet {n} of {len(groups)}, {size_text(group[0].stat.st_size)} each")
        for k, item in enumerate(group, 1):
            print(f"  {k}. {show(item.path)}{'  (linked, always kept)' if item.linked else ''}")
        while True:
            answer = ask("Keep: ").lower().replace(",", " ")
            words = answer.split()
            if not words or answer == "done":
                break
            if all(w.isdecimal() and 1 <= int(w) <= len(group) for w in words):
                kept = {int(w) - 1 for w in words}
                keeper = group[min(kept)]
                pairs += [(keeper, item) for k, item in enumerate(group)
                          if k not in kept and not item.linked]
                break
            print("  That isn't on the list. Try again.")
        if answer == "done":
            break
    return pairs


def still_safe(keeper, extra):
    """Compare every byte again, right before shredding."""
    try:
        return (keeper.unchanged() and extra.unchanged()
                and not os.path.samefile(keeper.path, extra.path)
                and filecmp.cmp(keeper.path, extra.path, shallow=False))
    except OSError:
        return False


def shred(pairs):
    filecmp.clear_cache()
    gone, freed, changed, stuck = 0, 0, [], []
    for n in range(0, len(pairs), BATCH):
        ready = []
        for keeper, extra in pairs[n:n + BATCH]:
            (ready if still_safe(keeper, extra) else changed).append(extra)
        if ready:
            subprocess.run(["bleachbit", "--shred", *(i.path for i in ready)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        for item in ready:
            if os.path.lexists(item.path):
                stuck.append(item)
            else:
                gone += 1
                freed += item.stat.st_size
        progress(f"{min(n + BATCH, len(pairs))} of {len(pairs)} processed")
    progress("")
    print(f"\nShredded {gone} extra copies and freed {size_text(freed)}.")
    for label, items in (("changed since the check, so left alone", changed),
                         ("could not be shredded; check these, they may be damaged", stuck)):
        if items:
            print(f"{len(items)} {label}:")
            for item in items:
                print(f"  {show(item.path)}")
    return 1 if changed or stuck else 0


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("places", nargs="*", metavar="FOLDER", help="what to check")
    parser.add_argument("--preview", action="store_true", help="never offer to shred")
    parser.add_argument("--all", action="store_true", dest="everything",
                        help="also check hidden, backup and program folders")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")
    if os.geteuid() == 0:
        sys.exit("Run this without sudo.")
    places = [check_place(p) for p in args.places or [pick_place()]]
    if len(places) == 1 and places[0].is_file():
        sys.exit("That's a single file. Name a folder too, so there's something to compare.")

    print("Looking for duplicates ...")
    items, left_alone, unreadable = find_files(places, args.everything)
    groups, failed = find_duplicates(items)
    progress("")
    print(f"\rChecked {len(items)} files.")
    if left_alone:
        print(f"Left alone: {left_alone} hidden, backup or program folders (--all includes them).")
    if unreadable + failed:
        print(f"Could not read {unreadable + failed} files or folders.")
    if not groups:
        print("No duplicates found.")
        return 0

    pairs = [(g[0], item) for g in groups for item in g[1:] if not item.linked]
    print_groups(groups if args.preview else groups[:SHOW])
    print(f"\n{len(pairs)} extra copies in {len(groups)} sets, using "
          f"{size_text(sum(e.stat.st_size for _, e in pairs))}.")
    if args.preview:
        print("Preview only. Nothing was changed.")
        return 0
    if not shutil.which("bleachbit"):
        sys.exit("BleachBit isn't installed, so nothing was changed.")

    while True:
        if len(groups) > SHOW:
            print(f"Only the {SHOW} biggest sets are shown above. Type list to see them all.")
        print("\n  shred   shred every file marked extra")
        print("  choose  go through the sets one at a time")
        print("  Enter   change nothing")
        answer = ask("Shredding can't be undone. What would you like to do? ").lower()
        if answer == "list":
            print_groups(groups)
            continue
        if answer == "choose":
            pairs = choose(groups)
            if pairs:
                print("\nThese will be shredded:")
                for _, extra in pairs:
                    print(f"  {show(extra.path)}")
                answer = ask(f"Shred these {len(pairs)} files for good? Type shred: ").lower()
        if answer != "shred" or not pairs:
            print("Nothing was changed.")
            return 0
        print("\nComparing each file once more, then shredding ...")
        return shred(pairs)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nStopped. Anything already shredded is gone; the rest was left alone.")
