#!/usr/bin/env python3
"""Independent SSE consumer with durable inbox/cursor, outbox and reconnects."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from transport import RemoteError, request


def clean_name(name):
    name = re.sub(r'\[[A-Z0-9/]+\]\s+', '', name)
    name = re.sub(r'(\w+\.)+(\w+)', r'\1\2', name)
    return name.replace('>', '&gt;').replace('<', '&lt;')


def frames(response):
    """SSE grammar: ignore comments, combine data lines, dispatch at blank line."""
    fields, data = {}, []
    while True:
        line = response.readline()
        if not line:
            return
        line = line.decode().rstrip('\r\n')
        if not line:
            if data:
                yield fields, json.loads('\n'.join(data))
            fields, data = {}, []
        elif not line.startswith(':'):
            key, _, value = line.partition(':')
            value = value[1:] if value.startswith(' ') else value
            if key == 'data':
                data.append(value)
            else:
                fields[key] = value


class Notifier:
    def __init__(self, directory, tracker, webhook, cluster, public, fixed_now=None):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(Path(directory) / 'notifier.db', check_same_thread=False)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS seen (cluster TEXT,job TEXT,phase TEXT,PRIMARY KEY(cluster,job,phase));
            CREATE TABLE IF NOT EXISTS outbox (key TEXT PRIMARY KEY,body TEXT,attempts INTEGER,due INTEGER);
        ''')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('cursor','0')")
        self.lock = threading.RLock()
        self.tracker, self.webhook, self.cluster = tracker.rstrip('/'), webhook.rstrip('/'), cluster
        self.public, self.fixed_now = public.rstrip('/'), fixed_now

    def now(self):
        return self.fixed_now if self.fixed_now is not None else int(time.time() * 1000)

    def cursor(self):
        return int(self.db.execute("SELECT value FROM meta WHERE key='cursor'").fetchone()[0])

    def accept(self, fields, event):
        identity = int(fields['id'])
        if identity != event['id'] or fields.get('event') != event['kind']:
            raise ValueError('inconsistent event')
        with self.lock:
            with self.db:
                if identity <= self.cursor():
                    return
                if event['kind'] == 'job.updated' and (not self.cluster or event['cluster'] == self.cluster):
                    self.enqueue(event)
                self.db.execute("UPDATE meta SET value=? WHERE key='cursor'", (str(identity),))

    def enqueue(self, event):
        detail = event['data']['details']
        state = detail['state']
        if state == 'GONE':
            return
        terminal = state in ('SUCCEEDED', 'KILLED', 'FAILED')
        phase = 'finished' if terminal else 'running'
        cluster, job = event['cluster'], detail['id']
        inserted = self.db.execute('INSERT OR IGNORE INTO seen VALUES (?,?,?)', (cluster, job, phase)).rowcount
        when = detail['finishTime'] if terminal else detail['startTime']
        if not inserted or detail['user'] == 'root' or not 0 <= self.now() - when <= 30000:
            return
        states = {'SUCCEEDED': 'finished *successfully*', 'KILLED': 'was *killed*', 'FAILED': '*crashed*'}
        message = states.get(state, 'is *running*')
        url = self.public + '/#/job/' + job
        text = '@' + detail['user'] + ' <' + url + '|' + clean_name(detail['name']) + '> ' + message
        key = hashlib.sha256((cluster + ':' + job + ':' + phase).encode()).hexdigest()
        payload = {'text': text, 'icon_emoji': ':elephant:', 'username': 'timberlake', 'link_names': True}
        self.db.execute('INSERT INTO outbox VALUES (?,?,0,0)', (key, json.dumps(payload)))

    def send_one(self):
        # Retry scheduling uses monotonic wall time even with a fixed domain clock.
        now = int(time.time() * 1000)
        with self.lock:
            row = self.db.execute('SELECT key,body,attempts FROM outbox WHERE due<=? ORDER BY key LIMIT 1', (now,)).fetchone()
        if row is None:
            return
        key, body, attempts = row
        try:
            request(self.webhook, '/webhook', 'POST', json.loads(body), key, raw=True)
        except RemoteError:
            with self.lock:
                with self.db:
                    self.db.execute('UPDATE outbox SET attempts=?,due=? WHERE key=?',
                                    (attempts + 1, now + min(1000, 50 * 2 ** min(attempts, 10)), key))
        else:
            with self.lock:
                with self.db:
                    self.db.execute('DELETE FROM outbox WHERE key=?', (key,))

    def sender(self):
        while True:
            self.send_one()
            time.sleep(.02)

    def run(self):
        threading.Thread(target=self.sender, daemon=True).start()
        delay = .05
        while True:
            try:
                with self.lock:
                    cursor = self.cursor()
                url = self.tracker + '/sse?' + urlencode({'after': cursor})
                with urlopen(Request(url, headers={'Last-Event-ID': str(cursor)}), timeout=2) as response:
                    if response.headers.get_content_type() != 'text/event-stream':
                        raise ValueError('not SSE')
                    for fields, event in frames(response):
                        self.accept(fields, event)
                        delay = .05
            except HTTPError as exc:
                if exc.code == 410:
                    # Retention overran this consumer: expose a persistent, explicit fault.
                    with self.lock:
                        with self.db:
                            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('error','cursor_expired')")
                    print('cursor_expired', file=sys.stderr, flush=True)
                    raise SystemExit(3)
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(delay)
            delay = min(1, delay * 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tracker', required=True)
    parser.add_argument('--webhook', required=True)
    parser.add_argument('--cluster', default='')
    parser.add_argument('--public-url', default='http://timberlake.local')
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--now', type=int)
    args = parser.parse_args()
    Notifier(args.data_dir, args.tracker, args.webhook, args.cluster, args.public_url, args.now).run()


if __name__ == '__main__':
    main()
