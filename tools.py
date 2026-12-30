#!/usr/bin/env python3
"""One menu for all your tools.

  tools.py           pick from a menu
  tools.py NAME      open one directly: pdf, duplicates, sky or backup
  tools.py buttons   choose what the widget's last two buttons open

Any other .py or .sh script you put in this folder is added to the menu by
itself. The desktop widget uses this file too, so keep it in the same folder as
the other scripts.
"""
import ast
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---- These come first in the menu, with these names ----
TOOLS = {
    "pdf": ("PDF tools", "pdf-tools.py"),
    "duplicates": ("Find duplicates", "shred-duplicates.py"),
    "sky": ("Tonight's sky", "sky.py"),
    "backup": ("Backup check", "backup_reminder.py"),
}
# The widget's buttons: words, picture, and the script to run. "menu" opens the whole list.
# The last two are yours to change with "tools.py buttons", which saves them in SETTINGS.
STANDARD = {
    "menu": ("Tools", "menu", ()),
    "duplicates": ("Find duplicates", "duplicates", ("shred-duplicates.py",)),
    "button1": ("PDF tools", "pdf", ("pdf-tools.py",)),
    "button2": ("Tonight's sky", "sky", ("sky.py",)),
}
YOURS = ("button1", "button2")
SETTINGS = Path.home() / ".config/tools-widget-buttons.json"
PICTURES = {"bolt": "Lightning bolt", "arrow": "Arrow going up", "circle": "Circling arrows",
            "pdf": "Page", "sky": "Stars", "safe": "Shield", "menu": "Wrench"}
NOT_LISTED = {"tools.py", "tools-widget.py"}
PDF_JOBS = ("merge", "split", "rotate", "ocr")


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        print()
        return ""


def run(script, *args):
    path = HERE / script
    if not path.is_file():
        print(f"{path} isn't there any more.")
        return 1
    if path.suffix == ".py":
        command = [sys.executable, str(path)]
    else:
        command = [str(path)] if os.access(path, os.X_OK) else ["bash", str(path)]
    sys.stdout.flush()
    return subprocess.run([*command, *map(str, args)]).returncode


def about(path):
    """The first line of a script's own description. The script isn't run."""
    try:
        words = path.read_text(errors="replace")
        if path.suffix == ".py":
            words = ast.get_docstring(ast.parse(words)) or ""
        else:
            words = next((line[1:] for line in words.splitlines()
                          if line.startswith("#") and not line.startswith("#!")), "")
        return next(iter(words.strip().splitlines()), "")
    except (OSError, SyntaxError, ValueError):
        return ""


def everything():
    """Return [(name, what it does, command)]: the tools above, then other scripts."""
    listed = [(tool[0], about(HERE / tool[1]), tool[1:]) for tool in TOOLS.values()
              if (HERE / tool[1]).is_file()]
    known = NOT_LISTED | {tool[1] for tool in TOOLS.values()}
    others = sorted(p for p in HERE.iterdir() if p.is_file() and p.suffix in (".py", ".sh")
                    and p.name not in known and not p.name.startswith("."))
    return listed + [(p.name, about(p), (p.name,)) for p in others]


def by_number(path):
    """Sort "page 2" before "page 10"."""
    return [(0, int(p), "") if p.isdecimal() else (1, 0, p)
            for p in re.split(r"([0-9]+)", Path(path).name.lower())]


def merge(files):
    files = sorted(files, key=by_number)
    if len(files) < 2:
        print("Merging needs two or more PDFs.")
        return 1
    print("They'll be joined in this order:")
    for n, file in enumerate(files, 1):
        print(f"  {n}. {Path(file).name}")
    answer = ask("Press Enter if that's right, or type a new order, like 2 1 3: ")
    if answer:
        words = answer.replace(",", " ").split()
        if sorted(words) != sorted(str(n) for n in range(1, len(files) + 1)):
            print("Each number has to appear once. Nothing was saved.")
            return 1
        files = [files[int(w) - 1] for w in words]
    return run("pdf-tools.py", "merge", *files)


def pdf_job(job, files):
    """Do one job on some files, asking for anything it needs."""
    if job == "merge":
        return merge(files)
    extra = []
    if job == "rotate":
        turn = ask("Turn right, left or over? ").lower()
        if turn not in ("right", "left", "over"):
            print("Nothing was saved.")
            return 1
        extra.append(turn)
    if job in ("rotate", "split"):
        pages = ask("Which pages, like 2-5,8? Press Enter for "
                    + ("all: " if job == "rotate" else "each page separately: "))
        if pages:
            extra.append(f"--pages={pages}")
    # A list, so one bad file doesn't stop the rest.
    return max([run("pdf-tools.py", job, file, *extra) for file in files])


def saved_buttons():
    try:
        chosen = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return {}
    return chosen if isinstance(chosen, dict) else {}


def works(button):
    """Whether a button is filled in properly and its script is still there."""
    try:
        words, picture, command = button
        return (bool(words.strip()) and isinstance(picture, str)
                and all(isinstance(part, str) for part in command)
                and (not command or (HERE / command[0]).is_file()))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def buttons():
    """Return {name: (words, picture, command)} for the widget, without any that won't work."""
    chosen = saved_buttons()
    found = {**STANDARD, **{name: chosen[name] for name in YOURS if name in chosen}}
    return {name: button for name, button in found.items() if works(button)}


def find_script(text):
    """Turn what someone typed into [script, extra words], or None if it can't be run."""
    try:
        # A plain location may have spaces in it. Otherwise, extra words can follow the script.
        words = [text] if Path(text).expanduser().is_file() else shlex.split(text)
        path = Path(words[0]).expanduser().absolute()
        if path.is_file() and (path.suffix in (".py", ".sh") or os.access(path, os.X_OK)):
            return [str(path), *words[1:]]
    except (IndexError, RuntimeError, ValueError):
        pass
    return None


def numbered(names):
    print("\n" + "\n".join(f"  {n}. {name}" for n, name in enumerate(names, 1)) + "\n")


def picked(answer, names):
    """Which one a typed number means, counting from 0, or None."""
    return int(answer) - 1 if answer.isdecimal() and 1 <= int(answer) <= len(names) else None


def choose_button():
    """Ask what one of the last two buttons should open. Return (name, button)."""
    now = buttons()
    print("These two buttons on the widget are yours to change:")
    numbered([now[name][0] if name in now else "(empty)" for name in YOURS])
    which = picked(ask("Which one? "), YOURS)
    if which is None:
        return None
    choices = everything()
    print("\nWhat should it open?")
    numbered([name for name, _, _ in choices])
    print("Or type where your own script is, like ~/scripts/photos.sh. Drag it here to fill it in.")
    answer = ask("A number, a script, or none for no button: ")
    if answer.lower() == "none":
        return YOURS[which], None
    n = picked(answer, choices)
    command = find_script(answer) if n is None else list(choices[n][2])
    if not command:
        print("\nThere's no script there that can be run.")
        return None
    script = Path(command[0])
    words = (choices[n][0] if n is not None and choices[n][0] != script.name else
             re.sub(r"[-_\s]+", " ", script.stem).strip().capitalize() or script.name)
    words = ask(f"\nWords on the button, two or three short ones. Enter for {words!r}: ") or words
    usual = next((b[1] for b in STANDARD.values() if list(b[2]) == command), "bolt")
    print("\nWhich picture?")
    numbered(PICTURES.values())
    n = picked(ask(f"Enter for {PICTURES.get(usual, 'the usual one').lower()}: "), PICTURES)
    return YOURS[which], (words, usual if n is None else list(PICTURES)[n], command)


def choose_buttons():
    choice = choose_button()
    if choice is None:
        print("Nothing was changed.")
        return 0
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps({**saved_buttons(), choice[0]: choice[1]}, indent=2) + "\n")
    except OSError as err:
        print(f"\nIt couldn't be saved: {err}")
        return 1
    print("\nSaved. The widget shows it within a few seconds.")
    return 0


def menu():
    choices = [*everything(), ("Change the widget's buttons",
                               "Choose what the last two buttons open.", None)]
    for n, (name, what, _) in enumerate(choices, 1):
        print(f"\n  {n}. {name}" + (f"\n     {what}" if what else ""))
    print()
    answer = ask("Which number? ")
    if not answer.isdecimal() or not 1 <= int(answer) <= len(choices):
        print("Nothing picked.")
        return 0
    print()
    command = choices[int(answer) - 1][2]
    return run(*command) if command else choose_buttons()


def main(args):
    if not args or args == ["menu"]:
        return menu()
    name, files = args[0], args[1:]
    if name in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if name == "pdf" and files and files[0] in PDF_JOBS:
        if len(files) < 2:
            print("No files were selected.")
            return 1
        return pdf_job(files[0], files[1:])
    if name in TOOLS:
        return run(*TOOLS[name][1:], *files)
    if name == "buttons":
        return choose_buttons()
    if name in YOURS:
        if name in buttons():
            return run(*buttons()[name][2])
        print("That button's script is missing. Run tools.py buttons to choose another.")
        return 1
    print(f"There's no tool called {name}. Try: {', '.join(TOOLS)}, buttons")
    return 2


if __name__ == "__main__":
    words = sys.argv[1:]
    # --pause keeps the window open afterwards, for the widget.
    pause = words[:1] == ["--pause"]
    try:
        code = main(words[1:] if pause else words)
    except KeyboardInterrupt:
        print("\nStopped.")
        code = 130
    if pause:
        try:
            input("\nPress Enter to close this window. ")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(code)
