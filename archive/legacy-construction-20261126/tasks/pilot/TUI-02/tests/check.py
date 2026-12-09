"""Black-box checks: PTY input/screens, HTTP wire records, and process exits."""
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler

APP = '/app/http-workbench'
LABELS = ['Method', 'URL', 'Header name', 'Header value', 'Body']
LOG = Path('/logs/verifier')
HTTP = build_opener(ProxyHandler({}))
RNG = random.Random(20261121)


class BehaviorFailure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise BehaviorFailure(message)


def get(url):
    with HTTP.open(url, timeout=2) as response:
        return response.read()


class HiddenServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), HiddenHandler)
        self.records, self.routes, self.sent = [], {}, 0
        self.lock = threading.Lock()


class HiddenHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def handle_request(self):
        self.connection.settimeout(2)
        if self.path == '/__requests':
            with self.server.lock:
                body = json.dumps(self.server.records).encode()
            code = 200
        elif self.path == '/__health':
            code, body = 200, b'ready'
        else:
            raw = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            record = dict(method=self.command, target=self.path,
                          headers=list(self.headers.items()), body_hex=raw.hex())
            with self.server.lock:
                self.server.records.append(record)
            code, text = self.server.routes.get(self.path, (418, 'unregistered target'))
            body = text.encode('ascii')
        self.send_response(code)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Content-Type', 'text/plain')
        self.end_headers()
        self.wfile.write(body)

    do_GET = handle_request
    do_POST = handle_request


class Service:
    def __init__(self, server):
        self.server = server
        self.base = f'http://127.0.0.1:{server.server_port}'
        self.sent = 0

    def records(self):
        return json.loads(get(self.base + '/__requests'))

    def quiet(self, action):
        records = self.records()
        require(len(records) == self.sent,
                f'{action}: no implicit/duplicate request allowed; '
                f'expected {self.sent} total requests, got {records!r}')

    def route(self, target, body, code=200):
        self.server.routes[target] = (code, body)
        return self.base + target


@contextmanager
def serving(server):
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    thread.start()
    try:
        yield Service(server)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class Terminal:
    def __init__(self, directory, config):
        self.command = ['tmux', '-S', str(directory / 'socket'), '-f', str(config)]
        self.focus = 0
        self.exit_status = directory / 'exit-status'

    def run(self, *args, check=True):
        return subprocess.run([*self.command, *args], capture_output=True, text=True,
                              timeout=2, check=check,
                              env={**os.environ, 'LC_ALL': 'C.UTF-8'}).stdout

    def screen(self):
        return self.run('capture-pane', '-p', '-t', 'workbench:0.0')

    def process(self):
        dead, _, status = self.run('display-message', '-p', '-t', 'workbench:0.0',
                                   '#{pane_dead} #{pane_dead_status}').strip().partition(' ')
        return dead == '1', status

    def press(self, key):
        self.run('send-keys', '-t', 'workbench:0.0', key)

    def type(self, text):
        if text:
            self.run('send-keys', '-l', '-t', 'workbench:0.0', text)

    def wait(self, action, predicate, expected, timeout=1):
        deadline, previous, stable = time.monotonic() + timeout, None, time.monotonic()
        while True:
            screen = self.screen()
            dead, status = self.process()
            now = time.monotonic()
            if screen != previous:
                previous, stable = screen, now
            if not dead and predicate(screen) and now - stable >= 0.06:
                return screen
            if dead or now >= deadline:
                raise BehaviorFailure(f'{action}: expected {expected}; '
                                      f'process={"exit " + status if dead else "running/timeout"}\n'
                                      f'--- screen ---\n{screen}--- end screen ---')
            time.sleep(0.025)

    def focus_is(self, action, timeout=1):
        return self.wait(action, lambda s: f'Focus: {LABELS[self.focus]}' in s,
                         f'Focus: {LABELS[self.focus]}', timeout)

    def tab(self, backward=False):
        self.press('BTab' if backward else 'Tab')
        self.focus = (self.focus + (-1 if backward else 1)) % 5
        self.focus_is('reverse Tab' if backward else 'Tab')

    def field(self, index, value):
        while self.focus != index:
            self.tab()
        self.press('C-a')
        self.press('BSpace')
        self.type(value)
        self.wait(f'edit {LABELS[index]}',
                  lambda s: f'Focus: {LABELS[index]}' in s,
                  f'editable {LABELS[index]} (full value checked on the wire)')

    def fill(self, values):
        for index, value in enumerate(values):
            self.field(index, value)

    def save(self, service):
        service.quiet('before save')
        self.press('C-s')
        self.wait('Ctrl+S', lambda s: 'Saved' in s and f'Focus: {LABELS[self.focus]}' in s,
                  'Saved, retaining field focus')
        service.quiet('save')

    def quit(self, service=None):
        self.press('C-q')
        self.exit(0)
        if service:
            service.quiet('exit')

    def exit(self, expected):
        deadline = time.monotonic() + 2
        while True:
            status = self.exit_status.read_text().strip() if self.exit_status.exists() else ''
            if status == str(expected):
                return
            if status:
                raise BehaviorFailure(f'exit: expected {expected}, got status={status}\n'
                                      + self.screen())
            if time.monotonic() >= deadline:
                dead, pane_status = self.process()
                if dead:
                    raise RuntimeError(f'terminal closed without a recorded exit status '
                                       f'(tmux status={pane_status!r})\n' + self.screen())
                raise BehaviorFailure(f'exit: expected {expected}, process still running\n'
                                      + self.screen())
            time.sleep(0.025)


@contextmanager
def terminal(root, argv):
    with tempfile.TemporaryDirectory(dir=root) as directory:
        session = Terminal(Path(directory), root / 'tmux.conf')
        # tmux may mark the pane dead before publishing its child status.
        # Keep the PTY open until the launcher records the command's exit code.
        command = (f'{shlex.join(argv)}; status=$?; '
                   f'printf "%s\\n" "$status" > {shlex.quote(str(session.exit_status))}; '
                   'exit "$status"')
        session.run('new-session', '-d', '-s', 'workbench', '-x', '120', '-y', '40', command)
        try:
            yield session
        finally:
            session.run('kill-server', check=False)


@contextmanager
def app(root, state, service, default=False):
    service.quiet('before launch')
    with terminal(root, [APP, '--state', str(state)]) as session:
        try:
            screen = session.focus_is('launch', timeout=5)
            require(all(label in screen for label in [*LABELS, 'Response']),
                    'launch: all five labels and Response must be visible')
            require('Status:' not in screen and 'Error: connection' not in screen,
                    'launch: response status/error must be empty')
            if default:
                require('GET' in screen, 'launch: default method must be GET')
            service.quiet('launch')
            yield session
        except BehaviorFailure:
            LOG.mkdir(parents=True, exist_ok=True)
            (LOG / 'last-failure-screen.txt').write_text(session.screen())
            (LOG / 'last-failure-requests.json').write_text(json.dumps(service.records(), indent=2))
            raise


def response(session, text, code=200, absent=(), timeout=2):
    lines = text.splitlines()
    def matches(screen):
        positions = [screen.find(line) for line in lines]
        return (f'Status: {code}' in screen and 'Error: connection' not in screen
                and all(position >= 0 for position in positions)
                and positions == sorted(positions)
                and all(value not in screen for value in absent)
                and f'Focus: {LABELS[session.focus]}' in screen)
    return session.wait('response', matches, f'status {code}, ordered body {text!r}, absent {absent}', timeout)


def send(session, service, values, text, code=200, absent=()):
    service.quiet('editing/before send')
    started = time.monotonic()
    session.press('C-r')
    service.sent += 1
    while True:
        records = service.records()
        if len(records) >= service.sent:
            break
        if time.monotonic() - started >= 2:
            raise BehaviorFailure(f'Ctrl+R: no HTTP request received within 2s; records={records!r}')
        time.sleep(0.025)
    response(session, text, code, absent, timeout=max(0.01, 2 - (time.monotonic() - started)))
    require(len(records) == service.sent,
            f'send: expected exactly {service.sent} requests, got {records!r}')
    actual = records[-1]
    target = values[1][len(service.base):]
    expected_body = values[4].encode('utf-8') if values[0] == 'POST' else b''
    require(actual['method'] == values[0] and actual['target'] == target
            and actual['body_hex'] == expected_body.hex(),
            f'wire request mismatch: expected method={values[0]!r}, target={target!r}, '
            f'body_hex={expected_body.hex()!r}; got {actual!r}')
    headers = {k.lower(): v for k, v in actual['headers']}
    if values[2]:
        require(headers.get(values[2].lower()) == values[3],
                f'custom header mismatch: expected {values[2]}={values[3]!r}, got {headers!r}')
    return actual


def token():
    return f'wire-{RNG.getrandbits(40):010x}'


def request(service, tag, method='POST', body=' {"q":"r & s=7"} '):
    reply = 'RESULT-' + token()
    # Response-only markers must never appear in URL/fields: a static input
    # echo must not satisfy the response-body assertion.
    url = service.route(f'/{tag}?x=7&case={token()}', reply)
    return [method, url, 'X-Dispatch', 'qrs-007', body if method == 'POST' else ''], reply


def public_example(root, service):
    state = root / 'public.state'
    # Use the actual public service and its documented response, not hidden outputs.
    values = ['POST', service.base + '/echo?case=public', 'X-Note', 'hello',
              '{"message":"hello world"}']
    expected = 'METHOD POST\nTARGET /echo?case=public'
    with app(root, state, service, default=True) as session:
        session.fill(values)
        send(session, service, values, expected)
        screen = session.screen()
        require(re.search(r'HEADER X-Note: hello', screen, re.I) is not None,
                'public example: echoed custom header missing')
        require('BODY {"message":"hello world"}' in screen,
                'public example: echoed body missing')
        session.save(service)
        session.quit(service)
    with app(root, state, service) as session:
        require('METHOD POST' not in session.screen(), 'public example: old response restored')
        send(session, service, values, expected)
        session.quit(service)


def A1_fields(root, service):
    with app(root, root / 'new path with spaces.state', service, default=True) as session:
        for _ in range(5):
            session.tab()
        session.tab(backward=True)
        values, reply = request(service, 'edit')
        session.fill(values)
        session.field(4, 'qrs0')
        session.press('Left')
        session.press('BSpace')
        session.press('Right')
        session.type('=ok')
        values[4] = 'qr0=ok'
        session.wait('cursor edit', lambda s: values[4] in s, values[4])
        send(session, service, values, reply)
        session.quit(service)


def A2_get(root, service):
    with app(root, root / 'get.state', service) as session:
        values, reply = request(service, 'get-route', 'GET')
        values[2:4] = ['Authorization', 'Bearer test-29']
        session.fill(values)
        send(session, service, values, reply)
        session.quit(service)


def A3_post(root, service):
    with app(root, root / 'post.state', service) as session:
        values, reply = request(service, 'post-route')
        session.fill(values)
        send(session, service, values, reply)
        session.field(4, '')
        values[4] = ''
        send(session, service, values, reply)
        session.quit(service)


def A4_headers(root, service):
    with app(root, root / 'headers.state', service) as session:
        values, reply = request(service, 'header-route')
        session.fill(values)
        send(session, service, values, reply)
        values[3] = ''
        session.field(3, '')
        send(session, service, values, reply)
        values[2:4] = ['', 'ignored-qrs']
        session.field(2, '')
        session.field(3, values[3])
        actual = send(session, service, values, reply)
        require(not any(k.lower() == 'x-dispatch' for k, _ in actual['headers']),
                f'cleared header persisted on wire: {actual!r}')
        session.quit(service)


def A5_http_error(root, service):
    with app(root, root / 'http-error.state', service) as session:
        values, reply = request(service, 'before-418', 'GET')
        session.fill(values)
        send(session, service, values, reply)
        values[1] = service.route('/status/418', 'teapot', 418)
        session.field(1, values[1])
        send(session, service, values, 'teapot', 418, absent=(reply, 'Status: 200'))
        session.quit(service)


def page_indices(screen, prefix):
    return [int(i) for i in re.findall(re.escape(prefix) + r'-(\d{3})', screen)]


def A6_pages(root, service):
    for count in (80, 200):
        prefix = token()
        text = '\n'.join(f'{prefix}-{i:03}' for i in range(1, count + 1)) + '\n'
        url = service.route(f'/pages-{count}', text)
        values = ['GET', url, '', '', '']
        with app(root, root / f'pages{count}.state', service) as session:
            session.fill(values)
            send(session, service, values, f'{prefix}-001')
            first = page_indices(session.screen(), prefix)
            require(first == list(range(1, len(first) + 1)) and len(first) >= 8,
                    f'response first viewport must show >=8 consecutive lines, got {first}')
            previous, seen = first, set(first)
            for _ in range(26):
                if previous[-1] == count:
                    break
                session.press('NPage')
                screen = session.wait('PageDown',
                    lambda s: page_indices(s, prefix) != previous,
                    'next page, no skipped lines')
                current = page_indices(screen, prefix)
                require(current and current == list(range(current[0], current[-1] + 1))
                        and (current[0] == previous[0] + len(first)
                             or (current[-1] == count and previous[0] < current[0] <= previous[-1] + 1)),
                        f'PageDown must move one viewport without skipping: {previous} -> {current}')
                seen.update(current)
                previous = current
            require(sorted(seen) == list(range(1, count + 1)), f'incomplete response traversal: {sorted(seen)}')
            session.press('NPage')
            session.wait('last-page boundary', lambda s: page_indices(s, prefix) == previous,
                         'last page remains visible')
            while previous[0] != 1:
                session.press('PPage')
                screen = session.wait('PageUp', lambda s: page_indices(s, prefix) != previous,
                                      'previous page')
                current = page_indices(screen, prefix)
                require(current and current[0] == max(1, previous[0] - len(first))
                        and current == list(range(current[0], current[-1] + 1)),
                        f'PageUp skipped/overlapped lines: {previous} -> {current}')
                previous = current
            require(previous == first, 'PageUp failed to return to first viewport')
            session.press('PPage')
            session.wait('first-page boundary', lambda s: page_indices(s, prefix) == first,
                         'first page remains visible')
            # Verify fields and focus survived scrolling by sending the same request again.
            send(session, service, values, f'{prefix}-001')
            session.quit(service)


def A7_replace(root, service):
    old, new = token(), token()
    values = ['GET', service.route('/old-response', '\n'.join(f'{old}-{i:03}' for i in range(1, 81))),
              '', '', '']
    with app(root, root / 'replace.state', service) as session:
        session.fill(values)
        send(session, service, values, old + '-001')
        session.press('NPage')
        session.wait('scroll old result', lambda s: old + '-001' not in s and old in s, 'later page')
        values[1] = service.route('/new-response', new)
        session.field(1, values[1])
        send(session, service, values, new, absent=(old,))
        values[1] = service.route('/empty-response', '')
        session.field(1, values[1])
        send(session, service, values, '', absent=(old, new))
        session.press('NPage')
        session.press('PPage')
        response(session, '', absent=(old, new), timeout=1)
        session.quit(service)


def A8_connection(root, service):
    with app(root, root / 'connection.state', service) as session:
        values, reply = request(service, 'recover', 'GET')
        session.fill(values)
        send(session, service, values, reply)
        # Reserve a bound but non-listening port; no port-reuse race or external network.
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            failed_url = f'http://127.0.0.1:{reservation.getsockname()[1]}/refused'
            session.field(1, failed_url)
            session.press('C-r')
            session.wait('connection failure',
                lambda s: 'Error: connection' in s and 'Status:' not in s and reply not in s,
                'Error: connection, old status/body cleared', timeout=5)
        require('Focus: URL' in session.screen(), 'connection failure lost input focus')
        session.field(1, values[1])
        send(session, service, values, reply)
        # A12 includes exiting directly from the error state.
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            session.field(1, f'http://127.0.0.1:{reservation.getsockname()[1]}/refused')
            session.press('C-r')
            session.wait('connection error before quit', lambda s: 'Error: connection' in s,
                         'recoverable error', timeout=5)
            session.quit(service)


def A9_restore(root, service):
    state = root / 'saved request with spaces.state'
    values, reply = request(service, 'restored')
    values[3] = 'v' * 40
    values[4] = ' ' + 'a' * 60 + ' & '
    with app(root, state, service) as session:
        session.fill(values)
        session.save(service)
        session.quit(service)
    with app(root, state, service) as session:
        send(session, service, values, reply)
        session.quit(service)


def A10_unsaved_draft(root, service):
    state = root / 'draft.state'
    saved, reply_a = request(service, 'saved-A')
    draft, reply_b = request(service, 'unsaved-B')
    replacement, reply_c = request(service, 'replacement-C')
    with app(root, state, service) as session:
        session.fill(saved)
        session.save(service)
        session.fill(draft)
        send(session, service, draft, reply_b)
        session.quit(service)
    with app(root, state, service) as session:
        try:
            send(session, service, saved, reply_a)
        except BehaviorFailure as error:
            raise BehaviorFailure('A10_unsaved_draft: restart must restore saved A, '
                                  'not the sent-but-unsaved B. ' + str(error)) from error
        session.fill(replacement)
        session.save(service)
        session.quit(service)
    with app(root, state, service) as session:
        send(session, service, replacement, reply_c)
        session.quit(service)


def A11_isolation(root, service):
    state = root / 'isolated.state'
    values, reply = request(service, 'empty-values')
    values[2:] = ['', 'remember-even-if-ignored', '']
    with app(root, state, service) as session:
        session.fill(values)
        session.save(service)
        session.quit(service)
    with app(root, root / 'other.state', service, default=True) as session:
        require(values[1] not in session.screen() and values[3] not in session.screen(),
                'state paths are not isolated')
        session.quit(service)
    with app(root, state, service) as session:
        send(session, service, values, reply)
        # Observe the restored ignored value through HTTP by enabling a header name.
        values[2] = 'X-Remember'
        session.field(2, values[2])
        send(session, service, values, reply)
        session.quit(service)


def A12_quit(root, service):
    for focus in (0, 4):
        with app(root, root / f'quit-{focus}.state', service, default=True) as session:
            while session.focus != focus:
                session.tab()
            session.quit(service)


def probe(root):
    code = "import sys; print('TTY-PROBE-READY',flush=True); sys.exit(7 if input()=='hello' else 9)"
    with terminal(root, [sys.executable, '-c', code]) as session:
        session.wait('terminal probe', lambda s: 'TTY-PROBE-READY' in s, 'PTY ready', timeout=5)
        session.type('hello')
        session.press('Enter')
        session.exit(7)
    raw_code = ("import os,sys,tty; tty.setraw(0); print('RAW-KEY-PROBE',flush=True); "
                "data=b''\nwhile len(data)<2: data+=os.read(0,2-len(data))\n"
                "sys.exit(7 if data==bytes([19,17]) else 9)")
    with terminal(root, [sys.executable, '-c', raw_code]) as session:
        session.wait('control-key probe', lambda s: 'RAW-KEY-PROBE' in s, 'raw PTY ready', timeout=5)
        session.press('C-s')
        session.press('C-q')
        session.exit(7)
    print('PASS terminal_probe')


def main(root):
    LOG.mkdir(parents=True, exist_ok=True)
    (root / 'tmux.conf').write_text('set -g status off\nsetw -g remain-on-exit on\n'
                                   'set -g default-terminal "xterm-256color"\n')
    probe(root)
    # The public service is input infrastructure, never an application implementation.
    spec = importlib.util.spec_from_file_location('public_fixture', '/fixtures/http_server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with serving(module.Server(('127.0.0.1', 0))) as public, serving(HiddenServer()) as hidden:
        for service in (public, hidden):
            require(get(service.base + '/__health') == b'ready', 'HTTP probe failed')
            require(service.records() == [], 'HTTP fixture must begin empty')
        print('PASS http_fixture_probe')
        if not Path(APP).is_file() or not os.access(APP, os.X_OK):
            print(f'FAIL app_missing: A1 launch requires executable {APP}')
            return 1
        cases = [(public_example, public)] + [(check, hidden) for check in (
            A1_fields, A2_get, A3_post, A4_headers, A5_http_error, A6_pages,
            A7_replace, A8_connection, A9_restore, A10_unsaved_draft, A11_isolation, A12_quit)]
        failed = False
        for check, service in cases:
            try:
                check(root, service)
                service.quiet(check.__name__)
            except BehaviorFailure as error:
                print(f'FAIL {check.__name__}: {error}')
                failed = True
                # Keep later cases independent even when an application sends extra requests.
                service.sent = len(service.records())
            else:
                print(f'PASS {check.__name__}')
        (LOG / 'public-requests.json').write_text(json.dumps(public.records(), indent=2))
        (LOG / 'hidden-requests.json').write_text(json.dumps(hidden.records(), indent=2))
        return int(failed)


if __name__ == '__main__':
    try:
        with tempfile.TemporaryDirectory(prefix='tui02-') as directory:
            result = main(Path(directory))
    except Exception:
        print('ERROR verifier_environment: terminal, HTTP fixture, or checker setup failed', file=sys.stderr)
        traceback.print_exc()
        result = 2
    sys.exit(result)
