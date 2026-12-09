import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

APP = Path("/app/md-reader")
EXAMPLE = Path("/app/example.md")
START_TIMEOUT = 5
STEP_TIMEOUT = 2
FRAME_STABLE = 0.15


class BehaviorFailure(Exception):
    pass


class Terminal:
    def __init__(self, directory, config):
        self.command = ["tmux", "-S", str(directory / "socket"), "-f", str(config)]
        self.exit_status = directory / "exit-status"

    def run(self, *args, check=True):
        result = subprocess.run(
            [*self.command, *args],
            text=True,
            capture_output=True,
            timeout=STEP_TIMEOUT,
            check=check,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )
        return result.stdout

    def screen(self):
        return self.run("capture-pane", "-p", "-t", "reader:0.0")

    def process(self):
        dead, _, status = self.run(
            "display-message", "-p", "-t", "reader:0.0",
            "#{pane_dead} #{pane_dead_status}",
        ).strip().partition(" ")
        return (dead == "1", status)

    def press(self, key):
        self.run("send-keys", "-t", "reader:0.0", key)


@contextmanager
def terminal(root, argv):
    with tempfile.TemporaryDirectory(dir=root) as socket_dir:
        session = Terminal(Path(socket_dir), root / "tmux.conf")
        # Keep the PTY open until the launcher records the actual exit code.
        command = (f'{shlex.join(argv)}; status=$?; '
                   f'printf "%s\\n" "$status" > {shlex.quote(str(session.exit_status))}; '
                   'exit "$status"')
        session.run("new-session", "-d", "-s", "reader", "-x", "100", "-y", "32", command)
        try:
            yield session
        finally:
            session.run("kill-server", check=False)


def await_frame(session, operation, matches, expectation, timeout=STEP_TIMEOUT):
    deadline = time.monotonic() + timeout
    previous = None
    stable_since = time.monotonic()
    while True:
        screen = session.screen()
        dead, status = session.process()
        now = time.monotonic()
        if screen != previous:
            previous = screen
            stable_since = now
        if not dead and matches(screen) and now - stable_since >= FRAME_STABLE:
            return
        if dead or now >= deadline:
            state = f"exited with {status}" if dead else "running, frame timed out"
            raise BehaviorFailure(
                f"{operation}: expected {expectation}; process {state}\n"
                f"--- screen ---\n{screen.rstrip()}\n--- end screen ---"
            )
        time.sleep(0.04)


def await_exit(session, status=0):
    deadline = time.monotonic() + STEP_TIMEOUT
    while True:
        actual = session.exit_status.read_text().strip() if session.exit_status.exists() else ""
        if actual == str(status):
            return
        if actual or time.monotonic() >= deadline:
            if not actual and session.process()[0]:
                raise RuntimeError("Terminal closed without a recorded exit status")
            state = f"exit {actual}" if actual else "still running"
            raise BehaviorFailure(
                f"quit: expected exit {status}, got {state}\n"
                f"--- screen ---\n{session.screen().rstrip()}\n--- end screen ---"
            )
        time.sleep(0.04)


def ordered_rows(rows, predicates):
    rows = iter(rows)
    return all(any(predicate(row) for row in rows) for predicate in predicates)


def directory_matches(rows, titles, selected):
    patterns = []
    for index, title in enumerate(titles):
        name = rf"(?<![A-Za-z0-9]){re.escape(title)}(?![A-Za-z0-9])"
        if index == selected:
            name = rf"> +{re.escape(title)}(?![A-Za-z0-9])"
        patterns.append(re.compile(name).search)
    marked = [
        row for row in rows
        if any(re.search(rf"> +{re.escape(title)}(?![A-Za-z0-9])", row) for title in titles)
    ]
    return len(marked) == 1 and ordered_rows(rows, patterns)


def state(session, operation, titles, selected, focus, visible, absent=(), startup=False):
    def matches(screen):
        rows = screen.splitlines()
        return (
            f"Focus: {focus}" in screen
            and directory_matches(rows, titles, selected)
            and ordered_rows(rows, [lambda row, text=text: text in row for text in visible])
            and all(screen.count(title) > titles.count(title) for title in visible if title in titles)
            and all(text not in screen for text in absent)
        )

    await_frame(
        session, operation, matches,
        f"focus {focus}, directory {titles} with item {selected + 1} selected, "
        f"visible in order {visible}, absent {absent}",
        START_TIMEOUT if startup else STEP_TIMEOUT,
    )


def step(session, key, titles, selected, focus, visible, absent=()):
    session.press(key)
    state(session, key, titles, selected, focus, visible, absent)


PUBLIC = ("Welcome", "Setup")
PUBLIC_INTRO = "Start with the field guide."
PUBLIC_SETUP = "Unpack the archive."
PUBLIC_END = "Keep the receipt."

LONG = ("Field Manual", "Tool Inventory", "Remote Appendix")
ORIGIN = "First numbered instruction."
SECOND = "Second numbered instruction."
THIRD = "Third numbered instruction."
FOURTH = "Fourth numbered instruction."
BEFORE_APPENDIX = "End of the inventory section."
APPENDIX = "Appendix starts with a signal."
APPENDIX_END = "Last line of the entire file."

DUPLICATE = ("Dispatch Guide", "Checks", "Transit", "Checks")
FIRST_CHECK = "Verify the north gate."
SECOND_CHECK = "Verify the west gate."


def write_inputs(root):
    long = root / "field manual.md"
    lines = ["# Field Manual", ORIGIN, SECOND, THIRD, FOURTH]
    lines.extend(f"Preparation note {n:02}." for n in range(40))
    lines.append("## Tool Inventory")
    lines.extend(f"Inventory note {n:02}." for n in range(40))
    lines.extend([BEFORE_APPENDIX, "## Remote Appendix", APPENDIX, APPENDIX_END])
    long.write_text("\n".join(lines) + "\n", encoding="utf-8")

    duplicate = root / "dispatch.md"
    lines = ["# Dispatch Guide", "Report to the dispatcher."]
    for index, (title, body) in enumerate(
        [("Checks", FIRST_CHECK), ("Transit", "Follow the marked route."), ("Checks", SECOND_CHECK)]
    ):
        lines.extend(f"Dispatch checkpoint {index}-{n:02}." for n in range(36))
        lines.extend([f"## {title}", body])
    duplicate.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return long, duplicate


def public_example(session):
    state(session, "launch", PUBLIC, 0, "Reader", ("Welcome", PUBLIC_INTRO), startup=True)
    step(session, "Tab", PUBLIC, 0, "Contents", (PUBLIC_INTRO,))
    step(session, "Down", PUBLIC, 1, "Contents", (PUBLIC_INTRO,))
    step(session, "Enter", PUBLIC, 1, "Contents", ("Setup", PUBLIC_SETUP), (PUBLIC_INTRO,))
    step(session, "Tab", PUBLIC, 1, "Reader", (PUBLIC_SETUP,), (PUBLIC_INTRO,))
    step(session, "Down", PUBLIC, 1, "Reader", (PUBLIC_SETUP, PUBLIC_END), (PUBLIC_INTRO,))
    session.press("q")
    await_exit(session)


def launch_and_contents(session):
    state(session, "launch", LONG, 0, "Reader", (LONG[0], ORIGIN), startup=True)


def reader_scroll(session):
    launch_and_contents(session)
    step(session, "Up", LONG, 0, "Reader", (LONG[0], ORIGIN))
    step(session, "Down", LONG, 0, "Reader", (ORIGIN, SECOND))
    step(session, "Down", LONG, 0, "Reader", (SECOND, THIRD), (ORIGIN,))
    step(session, "Up", LONG, 0, "Reader", (ORIGIN, SECOND))
    step(session, "Up", LONG, 0, "Reader", (LONG[0], ORIGIN))

    move_to_appendix(session)
    step(session, "Tab", LONG, 2, "Reader", (APPENDIX, APPENDIX_END))
    step(session, "Down", LONG, 2, "Reader", (APPENDIX, APPENDIX_END))
    step(session, "Down", LONG, 2, "Reader", (APPENDIX_END,), (APPENDIX,))
    step(session, "Down", LONG, 2, "Reader", (APPENDIX_END,), (APPENDIX,))


def focus_and_preview(session):
    launch_and_contents(session)
    step(session, "Down", LONG, 0, "Reader", (ORIGIN, SECOND))
    step(session, "Down", LONG, 0, "Reader", (SECOND, THIRD), (ORIGIN,))
    step(session, "Tab", LONG, 0, "Contents", (SECOND, THIRD), (ORIGIN,))
    step(session, "Up", LONG, 0, "Contents", (SECOND, THIRD), (ORIGIN,))
    step(session, "Down", LONG, 1, "Contents", (SECOND, THIRD), (ORIGIN,))
    step(session, "Down", LONG, 2, "Contents", (SECOND, THIRD), (ORIGIN,))
    step(session, "Down", LONG, 2, "Contents", (SECOND, THIRD), (ORIGIN,))
    step(session, "Tab", LONG, 2, "Reader", (SECOND, THIRD), (ORIGIN,))
    step(session, "Up", LONG, 2, "Reader", (ORIGIN, SECOND))


def move_to_appendix(session):
    step(session, "Tab", LONG, 0, "Contents", (LONG[0], ORIGIN), (APPENDIX,))
    step(session, "Down", LONG, 1, "Contents", (LONG[0], ORIGIN), (APPENDIX,))
    step(session, "Down", LONG, 2, "Contents", (LONG[0], ORIGIN), (APPENDIX,))
    step(session, "Enter", LONG, 2, "Contents", (LONG[2], APPENDIX),
         (ORIGIN, BEFORE_APPENDIX))


def jump_and_continue(session):
    launch_and_contents(session)
    move_to_appendix(session)
    step(session, "Tab", LONG, 2, "Reader", (APPENDIX, APPENDIX_END))
    step(session, "Down", LONG, 2, "Reader", (APPENDIX, APPENDIX_END))
    step(session, "Down", LONG, 2, "Reader", (APPENDIX_END,), (APPENDIX,))
    step(session, "Tab", LONG, 2, "Contents", (APPENDIX_END,), (APPENDIX,))
    step(session, "Up", LONG, 1, "Contents", (APPENDIX_END,), (APPENDIX,))
    step(session, "Up", LONG, 0, "Contents", (APPENDIX_END,), (APPENDIX,))
    step(session, "Enter", LONG, 0, "Contents", (LONG[0], ORIGIN), (APPENDIX_END,))


def duplicate_headings(session):
    intro = "Report to the dispatcher."
    state(session, "launch", DUPLICATE, 0, "Reader", (intro,), startup=True)
    step(session, "Tab", DUPLICATE, 0, "Contents", (intro,))
    step(session, "Down", DUPLICATE, 1, "Contents", (intro,))
    step(session, "Enter", DUPLICATE, 1, "Contents", ("Checks", FIRST_CHECK), (SECOND_CHECK,))
    step(session, "Down", DUPLICATE, 2, "Contents", (FIRST_CHECK,), (SECOND_CHECK,))
    step(session, "Down", DUPLICATE, 3, "Contents", (FIRST_CHECK,), (SECOND_CHECK,))
    step(session, "Enter", DUPLICATE, 3, "Contents", ("Checks", SECOND_CHECK), (FIRST_CHECK,))


def quit_from_contents(session):
    launch_and_contents(session)
    step(session, "Tab", LONG, 0, "Contents", (ORIGIN,))
    session.press("q")
    await_exit(session)


def probe(root):
    probe_code = (
        "import sys; print('TTY-PROBE-READY', flush=True); "
        "sys.exit(7 if sys.stdin.readline().strip() == 'hello' else 9)"
    )
    with terminal(root, [sys.executable, "-c", probe_code]) as session:
        await_frame(session, "terminal probe", lambda screen: "TTY-PROBE-READY" in screen,
                    "readable PTY screen", START_TIMEOUT)
        session.press("hello")
        session.press("Enter")
        await_exit(session, 7)


def main(root):
    (root / "tmux.conf").write_text(
        'set -g status off\nsetw -g remain-on-exit on\n'
        'set -g default-terminal "xterm-256color"\n',
        encoding="ascii",
    )
    probe(root)
    print("PASS terminal_probe")
    if not APP.is_file() or not os.access(APP, os.X_OK):
        print(f"FAIL app_missing: expected an executable at {APP}")
        return 1

    long, duplicate = write_inputs(root)
    cases = [
        (public_example, EXAMPLE),
        (launch_and_contents, long),
        (reader_scroll, long),
        (focus_and_preview, long),
        (jump_and_continue, long),
        (duplicate_headings, duplicate),
        (quit_from_contents, long),
    ]
    failed = False
    for check, path in cases:
        try:
            with terminal(root, [str(APP), str(path)]) as session:
                check(session)
        except BehaviorFailure as error:
            print(f"FAIL {check.__name__}: {error}")
            failed = True
        else:
            print(f"PASS {check.__name__}")
    return int(failed)


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="tui01-") as directory:
            result = main(Path(directory))
    except Exception:
        print("ERROR verifier_environment: terminal or test setup failed", file=sys.stderr)
        traceback.print_exc()
        result = 2
    sys.exit(result)
