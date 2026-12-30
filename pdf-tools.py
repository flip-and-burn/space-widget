#!/usr/bin/env python3
"""Merge, split, rotate and read PDFs, and make scanned ones searchable.

  pdf-tools.py                            pick from a menu
  pdf-tools.py merge A.pdf B.pdf ...      join PDFs, in the order you give them
  pdf-tools.py split A.pdf                save every page as its own PDF
  pdf-tools.py split A.pdf --pages 2-5,8  save just those pages as one PDF
  pdf-tools.py rotate A.pdf right         turn pages right, left or over
  pdf-tools.py rotate A.pdf left --pages 3
  pdf-tools.py text A.pdf                 save the words as a text file
  pdf-tools.py ocr A.pdf                  make a scanned PDF searchable

Your originals are never changed. Results are saved as new files next to the
first PDF, and nothing is overwritten. Everything happens on this computer.

Needs these once:  sudo apt install qpdf ocrmypdf poppler-utils
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TURNS = {"right": "+90", "left": "-90", "over": "+180"}
PAGES = re.compile(r"\d+(-\d+)?(,\d+(-\d+)?)*")
PACKAGES = {"qpdf": "qpdf", "ocrmypdf": "ocrmypdf", "pdftotext": "poppler-utils"}


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        print()
        return ""


def need(tool):
    if not shutil.which(tool):
        sys.exit(f"This needs {tool}. Install it with:  sudo apt install {PACKAGES[tool]}")


def run(*command):
    """Run a tool and stop with its own message if it fails."""
    done = subprocess.run([str(c) for c in command], stdin=subprocess.DEVNULL, text=True,
                          errors="replace", stderr=subprocess.PIPE)
    # qpdf uses 3 for "worked, but the PDF had small faults".
    if done.returncode and not (command[0] == "qpdf" and done.returncode == 3):
        message = done.stderr.strip()
        if re.search("password|encrypted", message, re.I):
            reason = "this PDF is locked with a password"
        elif "out of range" in message:
            reason = "this PDF doesn't have that many pages"
        elif "does not have language data" in message:
            reason = "that language isn't installed for OCR"
        else:
            reason = message or f"{command[0]} gave no reason"
        sys.exit(f"That didn't work: {reason}\nNo files were saved.")


def pdf(text):
    path = Path(text).expanduser().resolve()
    if not path.is_file():
        sys.exit(f"Not found: {path}")
    with open(path, "rb") as f:
        if b"%PDF-" not in f.read(1024):
            sys.exit(f"This isn't a PDF: {path.name}")
    return path


def check_pages(pages):
    pages = pages.replace(" ", "")
    if not PAGES.fullmatch(pages):
        sys.exit("Write pages like 3 or 2-5,8.")
    return pages


def free_name(path):
    """Add a number if the name is taken, so nothing is overwritten."""
    new, n = path, 2
    while os.path.lexists(new):
        new = path.with_name(f"{path.stem} {n}{path.suffix}")
        n += 1
    return new


def save(source, name, make):
    """Build the result in a temporary folder, then move it next to the original."""
    with tempfile.TemporaryDirectory(prefix=".pdf-tools-", dir=source.parent) as work:
        made = Path(work, "result" + Path(name).suffix)
        make(made)
        final = free_name(source.with_name(name))
        made.rename(final)
    print(f"Saved: {final}")
    return final


def merge(files):
    need("qpdf")
    if len(files) < 2:
        sys.exit("Merging needs at least two PDFs.")
    parts = [word for f in files for word in (f, "1-z")]
    save(files[0], f"{files[0].stem} merged.pdf",
         lambda out: run("qpdf", "--empty", "--pages", *parts, "--", out))


def split(file, pages=None):
    need("qpdf")
    if pages:
        save(file, f"{file.stem} pages {pages}.pdf",
             lambda out: run("qpdf", "--empty", "--pages", file, pages, "--", out))
        return
    save(file, f"{file.stem} pages",
         lambda out: (out.mkdir(), run("qpdf", "--split-pages", file, out / "page %d.pdf")))


def rotate(file, turn, pages=None):
    need("qpdf")
    save(file, f"{file.stem} rotated.pdf",
         lambda out: run("qpdf", f"--rotate={TURNS[turn]}:{pages or '1-z'}", file, out))


def text(file):
    need("pdftotext")
    final = save(file, f"{file.stem}.txt", lambda out: run("pdftotext", "-layout", file, out))
    if not final.read_text(errors="replace").strip():
        print("No words were found. It's probably a scan, so run ocr on it first.")


def ocr(file, language="eng"):
    need("ocrmypdf")
    print("Reading the pages. Long scans can take a while ...", flush=True)
    # skip-text leaves pages that already have real text as they are.
    save(file, f"{file.stem} searchable.pdf",
         lambda out: run("ocrmypdf", "--quiet", "--skip-text", "--rotate-pages",
                         "--output-type", "pdf", "-l", language, file, out))


def ask_files(question):
    try:
        words = shlex.split(ask(question))
    except ValueError:
        sys.exit("There's an unmatched quote mark in that. Try dragging the file in.")
    if not words:
        sys.exit("No file given. Nothing was saved.")
    return [pdf(w) for w in words]


def menu():
    print("  1. Merge PDFs into one\n  2. Split a PDF, or save some of its pages\n"
          "  3. Rotate pages\n  4. Save the words as a text file\n"
          "  5. Make a scan searchable (OCR)")
    choice = ask("Which number? ")
    if choice not in ("1", "2", "3", "4", "5"):
        sys.exit("Nothing picked.")
    if choice == "1":
        merge(ask_files("Drag in the PDFs, in order: "))
        return
    files = ask_files("Drag in the PDF: ")
    if len(files) > 1:
        sys.exit("That one works on a single PDF at a time.")
    file = files[0]
    if choice == "2":
        pages = ask("Which pages, like 2-5,8? Press Enter to save each page separately: ")
        split(file, check_pages(pages) if pages else None)
    elif choice == "3":
        turn = ask("Turn right, left or over? ").lower()
        if turn not in TURNS:
            sys.exit("Type right, left or over.")
        pages = ask("Which pages, like 2-5,8? Press Enter for all: ")
        rotate(file, turn, check_pages(pages) if pages else None)
    elif choice == "4":
        text(file)
    else:
        ocr(file)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest="job", metavar="JOB")
    job = jobs.add_parser("merge", help="join PDFs")
    job.add_argument("files", nargs="+")
    for name, about in (("split", "separate pages"), ("rotate", "turn pages"),
                        ("text", "save the words"), ("ocr", "make a scan searchable")):
        job = jobs.add_parser(name, help=about)
        job.add_argument("file")
        if name == "rotate":
            job.add_argument("turn", choices=TURNS)
        if name in ("split", "rotate"):
            job.add_argument("--pages", help="such as 2-5,8")
        if name == "ocr":
            job.add_argument("--language", default="eng", help="such as spa (default: eng)")
    args = parser.parse_args()
    pages = check_pages(args.pages) if getattr(args, "pages", None) else None
    if not args.job:
        menu()
    elif args.job == "merge":
        merge([pdf(f) for f in args.files])
    elif args.job == "split":
        split(pdf(args.file), pages)
    elif args.job == "rotate":
        rotate(pdf(args.file), args.turn, pages)
    elif args.job == "text":
        text(pdf(args.file))
    else:
        ocr(pdf(args.file), args.language)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped. No files were saved.")
    except OSError as err:
        sys.exit(f"Could not finish: {err}")
