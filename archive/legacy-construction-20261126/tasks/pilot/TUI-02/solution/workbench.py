#!/usr/bin/env python3
"""Reference implementation; only staged by Harbor's oracle phase."""
import argparse
import curses
import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit

LABELS = ['Method', 'URL', 'Header name', 'Header value', 'Body']


def workbench(screen, state):
    # cbreak alone leaves IXON active, swallowing Ctrl+S/Ctrl+Q as flow control.
    curses.raw()
    values = json.loads(state.read_text()) if state.exists() else ['GET', '', '', '', '']
    focus, cursor, selected = 0, len(values[0]), False
    status, saved, lines, offset = '', '', [], 0
    screen.keypad(True)

    def save():
        nonlocal saved
        state.write_text(json.dumps(values), encoding='utf-8')
        saved = 'Saved'

    def draw():
        height, width = screen.getmaxyx()
        screen.erase()
        screen.addnstr(0, 0, f'Focus: {LABELS[focus]}', width - 1)
        for index, (label, value) in enumerate(zip(LABELS, values)):
            prefix = f'{label}: '
            start = max(0, cursor - (width - len(prefix) - 3)) if index == focus else 0
            screen.addnstr(index + 2, 0, prefix + value[start:], width - 1,
                           curses.A_REVERSE if index == focus and selected else 0)
        screen.addnstr(8, 0, status + ('  ' + saved if saved else ''), width - 1)
        screen.addnstr(9, 0, 'Response', width - 1, curses.A_BOLD)
        for row, line in enumerate(lines[offset:offset + height - 11], start=10):
            screen.addnstr(row, 0, line, width - 1)
        screen.addnstr(height - 1, 0,
                       'Tab/Shift+Tab: field  Ctrl+R: send  Ctrl+S: save  '
                       'PageUp/PageDown: response  Ctrl+Q: quit', width - 1)
        screen.move(focus + 2, min(width - 2, len(LABELS[focus]) + 2 + cursor))
        screen.refresh()

    while True:
        draw()
        key = screen.getch()
        if key == 17:
            return
        if key == 19:
            save()
        elif key == 18:
            status, lines, offset = 'Sending', [], 0
            draw()
            connection = None
            try:
                parsed = urlsplit(values[1])
                connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=3)
                headers = {values[2]: values[3]} if values[2] else {}
                target = parsed.path or '/'
                if parsed.query:
                    target += '?' + parsed.query
                body = values[4].encode('utf-8') if values[0] == 'POST' else None
                connection.request(values[0], target, body=body, headers=headers)
                response = connection.getresponse()
                lines = response.read().decode('utf-8').splitlines()
                status = f'Status: {response.status}'
            except (OSError, ValueError, http.client.HTTPException):
                status, lines = 'Error: connection', []
            finally:
                if connection:
                    connection.close()
        elif key in (9, curses.KEY_BTAB):
            focus = (focus + (1 if key == 9 else -1)) % len(values)
            cursor, selected = len(values[focus]), False
        elif key in (curses.KEY_NPAGE, curses.KEY_PPAGE):
            page = screen.getmaxyx()[0] - 11
            if key == curses.KEY_NPAGE and offset + page < len(lines):
                offset += page
            elif key == curses.KEY_PPAGE:
                offset = max(0, offset - page)
        elif key == 1:
            selected = True
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            if selected:
                values[focus], cursor, selected = '', 0, False
            elif cursor:
                values[focus] = values[focus][:cursor - 1] + values[focus][cursor:]
                cursor -= 1
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            cursor = max(0, min(len(values[focus]), cursor + (1 if key == curses.KEY_RIGHT else -1)))
            selected = False
        elif 32 <= key <= 126:
            if selected:
                values[focus], cursor, selected = '', 0, False
            values[focus] = values[focus][:cursor] + chr(key) + values[focus][cursor:]
            cursor += 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    curses.wrapper(workbench, args.state)
