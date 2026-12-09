#!/usr/bin/env bash
set -eu

cat > /app/md-reader <<'PY'
#!/usr/bin/env python3
import argparse
import curses
from pathlib import Path


def read_document(path):
    lines = []
    headings = []
    for line in path.read_text(encoding="utf-8").splitlines():
        prefix, _, title = line.partition(" ")
        if prefix in {"#", "##"} and title:
            headings.append((title, len(lines)))
            line = title
        lines.append(line)
    return lines, headings


def reader(screen, lines, headings):
    position = 0
    selected = 0
    contents_focused = False
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    while True:
        height, width = screen.getmaxyx()
        screen.erase()
        screen.addnstr(0, 0, "Focus: Contents" if contents_focused else "Focus: Reader", width - 1)
        screen.addnstr(2, 0, "Contents", 33, curses.A_BOLD)
        screen.addnstr(2, 35, "Document", width - 36, curses.A_BOLD)

        for index, (title, _) in enumerate(headings[: max(0, height - 4)]):
            prefix = "> " if index == selected else "  "
            screen.addnstr(index + 3, 0, prefix + title, 33)

        for row, line in enumerate(lines[position : position + height - 4], start=3):
            screen.addnstr(row, 35, line, width - 36)

        screen.addnstr(height - 1, 0, "Tab: Switch  Up/Down: Move  Enter: Jump  q: Quit", width - 1)
        screen.refresh()
        key = screen.getch()
        if key == ord("q"):
            return
        if key == 9:
            contents_focused = not contents_focused
        elif key in (curses.KEY_UP, curses.KEY_DOWN):
            step = 1 if key == curses.KEY_DOWN else -1
            if contents_focused:
                selected = min(max(0, selected + step), len(headings) - 1)
            else:
                position = min(max(0, position + step), len(lines) - 1)
        elif contents_focused and key in (curses.KEY_ENTER, 10, 13):
            position = headings[selected][1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    curses.wrapper(reader, *read_document(args.path))
PY
chmod +x /app/md-reader
