#!/usr/bin/env python3
"""One menu for all your tools.

  tools.py           pick from a menu
  tools.py NAME      open one directly: pdf, duplicates, sky or backup
  tools.py buttons   choose what the widget's buttons open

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
# The widget's four buttons, left to right. They start blank, and "tools.py buttons" fills them in.
# The names only matter in SETTINGS. The last two are older, so choices saved before still work.
SLOTS = ("first", "second", "button1", "button2")
# Words and a picture to suggest for these scripts. No script means the whole menu.
SUGGESTED = (
    ("Tools", "menu", ()),
    ("Find duplicates", "duplicates", ("shred-duplicates.py",)),
    ("PDF tools", "pdf", ("pdf-tools.py",)),
    ("Tonight's sky", "sky", ("sky.py",)),
)
SETTINGS = Path.home() / ".config/tools-widget-buttons.json"
PICTURES = {"bolt": "Lightning bolt", "arrow": "Arrow going up", "circle": "Circling arrows",
            "pdf": "Page", "duplicates": "Two pages", "sky": "Stars", "safe": "Shield",
            "menu": "Wrench"}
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
    """Return {slot: (words, picture, command)} for the widget.

    A blank button is None, and so is one that won't work. A hidden one isn't there at all.
    """
    chosen = saved_buttons()
    return {slot: chosen[slot] if works(chosen.get(slot)) else None for slot in SLOTS
            if slot not in chosen or chosen[slot] is not None}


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


def choose_button(slot=None):
    """Ask what a button should open. Return (slot, button), or None to change nothing.

    The button is "blank" to empty it, or None to hide it.
    """
    now = buttons()
    names = ["(hidden)" if name not in now else now[name][0] if now[name] else "(blank)"
             for name in SLOTS]
    if slot not in SLOTS:
        print("The widget's buttons, left to right:")
        numbered(names)
        which = picked(ask("Which one? "), SLOTS)
        if which is None:
            return None
        slot = SLOTS[which]
    n = SLOTS.index(slot)
    choices = [*everything(), ("This menu of all the tools", "", ())]
    print(f"\nButton {n + 1} is {names[n]} now. What should it open?")
    numbered([name for name, _, _ in choices])
    print("Or type where your own script is, like ~/scripts/photos.sh. Drag it here to fill it in.")
    print("Type blank to empty the button, or none to hide it.")
    answer = ask("What should it open? ")
    if answer.lower() in ("blank", "none"):
        return slot, "blank" if answer.lower() == "blank" else None
    n = picked(answer, choices)
    command = find_script(answer) if n is None else list(choices[n][2])
    if command is None:
        print("\nThere's no script there that can be run.")
        return None
    usual = next((b for b in SUGGESTED if list(b[2]) == command), None)
    if usual:
        words, picture, _ = usual
    else:
        script, picture = Path(command[0]), "bolt"
        words = (choices[n][0] if n is not None and choices[n][0] != script.name else
                 re.sub(r"[-_\s]+", " ", script.stem).strip().capitalize() or script.name)
    words = ask(f"\nWords on the button, two or three short ones. Enter for {words!r}: ") or words
    print("\nWhich picture?")
    numbered(PICTURES.values())
    n = picked(ask(f"Enter for {PICTURES[picture].lower()}: "), PICTURES)
    return slot, (words, picture if n is None else list(PICTURES)[n], command)


def choose_buttons(slot=None):
    choice = choose_button(slot)
    if choice is None:
        print("Nothing was changed.")
        return 0
    slot, button = choice
    saved = {**saved_buttons(), slot: button}
    if button == "blank":
        del saved[slot]
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(saved, indent=2) + "\n")
    except OSError as err:
        print(f"\nIt couldn't be saved: {err}")
        return 1
    print("\nSaved. The widget shows it within a few seconds.")
    if button is None:
        print(f"To bring the button back, run:\n  {HERE / 'tools.py'} buttons")
    elif button != "blank":
        print("To change it later, right-click the button.")
    return 0


def menu():
    choices = [*everything(), ("Change the widget's buttons",
                               "Choose what each button opens, or empty it.", None)]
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
        return choose_buttons(*files[:1])
    if name in SLOTS:
        button = buttons().get(name)
        if button:
            return run(*button[2]) if button[2] else menu()
        if saved_buttons().get(name):
            print("That button's script is missing. You can choose another.")
        return choose_buttons(name)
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
