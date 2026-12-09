"""Atomic source reconciliation, command outbox, event journal, and query snapshots."""
from copy import deepcopy
import base64
import hashlib
import hmac
import json
from pathlib import Path
import re
import sqlite3
import threading
from uuid import uuid4
from domain import Fault, TERMINAL, array, flow_view, integer, job_id, normalize_job, obj, public_job, require, text


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def request_hash(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def command_view(command):
    return {key: value for key, value in command.items() if key not in ('claimStart', 'requestId')}


class Store:
    def __init__(self, directory):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.db = sqlite3.connect(Path(directory) / 'tracker.db', check_same_thread=False)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS clusters (name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS records (cluster TEXT, source TEXT, id TEXT, body TEXT,
                PRIMARY KEY(cluster,source,id));
            CREATE TABLE IF NOT EXISTS jobs (cluster TEXT,id TEXT,body TEXT,PRIMARY KEY(cluster,id));
            CREATE TABLE IF NOT EXISTS receipts (cluster TEXT,source TEXT,sequence INTEGER,
                hash TEXT,response TEXT,PRIMARY KEY(cluster,source,sequence));
            CREATE TABLE IF NOT EXISTS commands (id TEXT PRIMARY KEY,cluster TEXT,job TEXT,
                request TEXT,user TEXT,body TEXT,receipt TEXT,UNIQUE(cluster,request));
            CREATE TABLE IF NOT EXISTS acknowledgements (id TEXT,generation INTEGER,hash TEXT,
                response TEXT,PRIMARY KEY(id,generation));
            CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY,cluster TEXT,body TEXT);
            CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY,body TEXT);
        ''')
        with self.db:
            for key, value in [('revision', '0'), ('cursor', '0'), ('floor', '0'), ('secret', uuid4().hex)]:
                self.db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', (key, value))

    def get_meta(self, name):
        return self.db.execute('SELECT value FROM meta WHERE key=?', (name,)).fetchone()[0]

    def set_meta(self, name, value):
        self.db.execute('UPDATE meta SET value=? WHERE key=?', (str(value), name))

    def revision(self):
        value = int(self.get_meta('revision')) + 1
        self.set_meta('revision', value)
        return value

    def health(self):
        return {'revision': int(self.get_meta('revision')), 'cursor': int(self.get_meta('cursor'))}

    def cluster_exists(self, name):
        require(self.db.execute('SELECT 1 FROM clusters WHERE name=?', (name,)).fetchone() is not None,
                404, 'not_found')

    def create_cluster(self, body):
        name = text(body.get('name'))
        require(re.fullmatch(r'[A-Za-z0-9_-]{1,40}', name) is not None)
        require(self.db.execute('SELECT 1 FROM clusters WHERE name=?', (name,)).fetchone() is None, 409, 'conflict')
        self.db.execute('INSERT INTO clusters VALUES (?)', (name,))
        self.revision()
        return 201, {'name': name}

    def clusters(self):
        return [{'name': row[0]} for row in self.db.execute('SELECT name FROM clusters ORDER BY name')]

    def emit(self, revision, kind, cluster, identity, data):
        cursor = int(self.get_meta('cursor')) + 1
        event = {'id': cursor, 'revision': revision, 'kind': kind, 'cluster': cluster,
                 'jobId': identity, 'data': data}
        self.db.execute('INSERT INTO events VALUES (?,?,?)', (cursor, cluster, encode(event)))
        self.set_meta('cursor', cursor)

    def selected(self, cluster=None):
        if cluster is None:
            rows = self.db.execute('SELECT body FROM jobs')
        else:
            rows = self.db.execute('SELECT body FROM jobs WHERE cluster=?', (cluster,))
        return [json.loads(row[0]) for row in rows]

    def job(self, cluster, identity):
        self.cluster_exists(cluster)
        identity = job_id(identity)
        row = self.db.execute('SELECT body FROM jobs WHERE cluster=? AND id=?', (cluster, identity)).fetchone()
        require(row is not None, 404, 'not_found')
        return json.loads(row[0])

    def batch(self, cluster, body, fingerprint=None, normalizer=normalize_job):
        self.cluster_exists(cluster)
        source = body.get('source')
        require(source in ('live', 'history'))
        sequence = integer(body.get('sequence'), 1)
        now = integer(body.get('now'))
        fingerprint = fingerprint or request_hash(body)
        previous = self.db.execute('SELECT hash,response FROM receipts WHERE cluster=? AND source=? AND sequence=?',
                                   (cluster, source, sequence)).fetchone()
        if previous is not None:
            require(previous[0] == fingerprint, 409, 'conflict')
            return 200, json.loads(previous[1])
        highest = self.db.execute('SELECT COALESCE(MAX(sequence),0) FROM receipts WHERE cluster=? AND source=?',
                                  (cluster, source)).fetchone()[0]
        require(sequence == highest + 1, 409, 'conflict')
        normalized = [normalizer(raw, cluster, source, now) for raw in array(body.get('jobs'))]
        identities = [job['details']['id'] for job in normalized]
        require(len(set(identities)) == len(identities))
        if source == 'live':
            self.db.execute('DELETE FROM records WHERE cluster=? AND source=?', (cluster, source))
        for job in normalized:
            self.db.execute('INSERT OR REPLACE INTO records VALUES (?,?,?,?)',
                            (cluster, source, job['details']['id'], encode(job)))
        old = {job['details']['id']: job for job in self.selected(cluster)}
        desired = {}
        for kind in ('live', 'history'):
            for identity, raw in self.db.execute('SELECT id,body FROM records WHERE cluster=? AND source=?', (cluster, kind)):
                desired[identity] = json.loads(raw)
        for identity, before in old.items():
            if identity not in desired:
                gone = deepcopy(before)
                gone.pop('revision', None)
                gone['details']['state'] = 'GONE'
                desired[identity] = gone
        flows = {job['flowID'] for job in desired.values() if job['flowID']}
        for flow in flows:
            flow_view(list(desired.values()), cluster, flow)
        revision = self.revision()
        changed = []
        for identity in sorted(desired):
            job = desired[identity]
            before = old.get(identity)
            comparison = deepcopy(before)
            if comparison is not None:
                comparison.pop('revision', None)
            if comparison == job:
                continue
            job['revision'] = before['revision'] + 1 if before else 1
            self.db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?,?)', (cluster, identity, encode(job)))
            self.emit(revision, 'job.updated', cluster, identity, public_job(job))
            changed.append(job)
        terminal = {job['details']['id'] for job in changed if job['details']['state'] in TERMINAL | {'GONE'}}
        pending = self.commands(cluster)
        for command in pending:
            if command['jobId'] in terminal and command['state'] in ('PENDING', 'LEASED'):
                command.update(state='SUPERSEDED', owner=None, expiresAt=None)
                self.save_command(command)
                self.emit(revision, 'kill.superseded', cluster, command['jobId'], command_view(command))
        receipt = {'sequence': sequence, 'revision': revision, 'cursor': int(self.get_meta('cursor'))}
        self.db.execute('INSERT INTO receipts VALUES (?,?,?,?,?)', (cluster, source, sequence, fingerprint, encode(receipt)))
        return 201, receipt

    def history(self, cluster, body):
        from history import history_job
        compiled = {'source': 'history', 'sequence': body.get('sequence'), 'now': body.get('now'),
                    'jobs': [history_job(body)]}
        return self.batch(cluster, compiled, request_hash({'route': 'history', 'body': body}))

    def command(self, identity):
        row = self.db.execute('SELECT body FROM commands WHERE id=?', (identity,)).fetchone()
        require(row is not None, 404, 'not_found')
        return json.loads(row[0])

    def commands(self, cluster=None):
        if cluster is not None:
            self.cluster_exists(cluster)
            rows = self.db.execute('SELECT body FROM commands WHERE cluster=? ORDER BY id', (cluster,))
        else:
            rows = self.db.execute('SELECT body FROM commands ORDER BY id')
        return [json.loads(row[0]) for row in rows]

    def save_command(self, command):
        self.db.execute('UPDATE commands SET body=? WHERE id=?', (encode(command), command['commandId']))

    def kill(self, cluster, identity, body):
        self.cluster_exists(cluster)
        identity = job_id(identity)
        key = text(body.get('requestId'))
        require(re.fullmatch(r'[A-Za-z0-9_-]{1,80}', key) is not None)
        user = text(body.get('user'))
        previous = self.db.execute('SELECT job,user,receipt FROM commands WHERE cluster=? AND request=?', (cluster, key)).fetchone()
        if previous is not None:
            require(previous[:2] == (identity, user), 409, 'conflict')
            return 200, json.loads(previous[2])
        job = self.job(cluster, identity)
        require(job['details']['user'] == user, 403, 'forbidden')
        require(job['details']['state'] not in TERMINAL | {'GONE'}, 409, 'conflict')
        require(not any(command['jobId'] == identity and command['state'] in ('PENDING', 'LEASED', 'ACKED')
                        for command in self.commands(cluster)), 409, 'conflict')
        cid = uuid4().hex
        receipt = {'commandId': cid, 'cluster': cluster, 'jobId': identity, 'user': user, 'state': 'PENDING'}
        command = {**receipt, 'applicationId': identity.replace('job_', 'application_', 1),
                   'generation': 0, 'owner': None, 'expiresAt': None, 'claimStart': None, 'requestId': key}
        self.db.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?)',
                        (cid, cluster, identity, key, user, encode(command), encode(receipt)))
        self.emit(self.revision(), 'kill.requested', cluster, identity, command_view(command))
        return 202, receipt

    def claim(self, identity, body):
        command = self.command(identity)
        owner = text(body.get('owner'))
        now = integer(body.get('now'))
        ttl = integer(body.get('ttl'), 1, 1000)
        if command['state'] == 'LEASED' and now < command['expiresAt']:
            require(command['owner'] == owner, 409, 'conflict')
            return command_view(command)
        require(command['state'] == 'PENDING' or command['state'] == 'LEASED' and now >= command['expiresAt'],
                409, 'conflict')
        command.update(state='LEASED', owner=owner, expiresAt=now + ttl,
                       generation=command['generation'] + 1, claimStart=now)
        self.save_command(command)
        self.emit(self.revision(), 'kill.claimed', command['cluster'], command['jobId'], command_view(command))
        return command_view(command)

    def acknowledge(self, identity, body):
        command = self.command(identity)
        owner = text(body.get('owner'))
        generation = integer(body.get('generation'), 1)
        now = integer(body.get('now'))
        outcome = body.get('outcome')
        require(outcome in ('accepted', 'retry', 'rejected'))
        digest = request_hash(body)
        old = self.db.execute('SELECT hash,response FROM acknowledgements WHERE id=? AND generation=?',
                              (identity, generation)).fetchone()
        if old is not None:
            require(old[0] == digest, 409, 'conflict')
            return json.loads(old[1])
        require(command['state'] == 'LEASED' and command['owner'] == owner and command['generation'] == generation,
                409, 'conflict')
        require(command['claimStart'] <= now < command['expiresAt'], 409, 'conflict')
        state = {'accepted': 'ACKED', 'retry': 'PENDING', 'rejected': 'REJECTED'}[outcome]
        command.update(state=state, owner=None, expiresAt=None)
        self.save_command(command)
        response = command_view(command)
        self.db.execute('INSERT INTO acknowledgements VALUES (?,?,?,?)', (identity, generation, digest, encode(response)))
        self.emit(self.revision(), 'kill.' + outcome, command['cluster'], command['jobId'], response)
        return response

    def cursor_payload(self, value):
        try:
            payload, signature = value.split('.')
            expected = hmac.new(self.get_meta('secret').encode(), payload.encode(), hashlib.sha256).hexdigest()
            require(hmac.compare_digest(signature, expected), 400)
            decoded = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
            require(isinstance(decoded, list) and len(decoded) == 2, 400)
            require(isinstance(decoded[0], str) and type(decoded[1]) is int and decoded[1] >= 0, 400)
            return decoded
        except (ValueError, TypeError, KeyError) as exc:
            raise Fault(400) from exc

    def page_cursor(self, identity, offset):
        payload = base64.urlsafe_b64encode(encode([identity, offset]).encode()).decode().rstrip('=')
        signature = hmac.new(self.get_meta('secret').encode(), payload.encode(), hashlib.sha256).hexdigest()
        return payload + '.' + signature

    def query_jobs(self, arguments):
        allowed = {'cluster', 'user', 'state', 'flowID', 'name', 'includeGone', 'limit', 'cursor'}
        require(set(arguments) <= allowed, 400)
        explicit = dict(arguments)
        cursor = explicit.pop('cursor', None)
        if cursor is not None:
            identity, offset = self.cursor_payload(cursor)
            row = self.db.execute('SELECT body FROM snapshots WHERE id=?', (identity,)).fetchone()
            require(row is not None, 400)
            snapshot = json.loads(row[0])
            query = snapshot['query']
            require(all(query.get(key) == value for key, value in explicit.items()), 400)
        else:
            identity, offset = uuid4().hex, 0
            query = {'includeGone': 'false', 'limit': '50', **explicit}
            require(query['includeGone'] in ('true', 'false'), 400)
            require(re.fullmatch(r'[0-9]+', query['limit']) is not None, 400)
            require(1 <= int(query['limit']) <= 100, 400)
            if 'cluster' in query:
                self.cluster_exists(query['cluster'])
            jobs = []
            for job in self.selected():
                detail = job['details']
                values = {'cluster': job['cluster'], 'user': detail['user'], 'state': detail['state'], 'flowID': job['flowID']}
                if any(key in query and query[key] != value for key, value in values.items()):
                    continue
                if query['includeGone'] == 'false' and detail['state'] == 'GONE':
                    continue
                if query.get('name', '').casefold() not in detail['name'].casefold():
                    continue
                jobs.append(public_job(job))
            jobs.sort(key=lambda job: (-job['details']['startTime'], job['cluster'], job['details']['id']))
            snapshot = {'query': query, 'jobs': jobs, 'revision': int(self.get_meta('revision'))}
            self.db.execute('INSERT INTO snapshots VALUES (?,?)', (identity, encode(snapshot)))
        limit = int(query['limit'])
        jobs = snapshot['jobs']
        next_offset = offset + limit
        return {'jobs': jobs[offset:next_offset], 'revision': snapshot['revision'],
                'nextCursor': self.page_cursor(identity, next_offset) if next_offset < len(jobs) else None}

    def read_events(self, after, limit=100, cluster=None):
        floor = int(self.get_meta('floor'))
        require(after >= floor, 410, 'cursor_expired')
        cursor = int(self.get_meta('cursor'))
        require(after <= cursor, 400)
        if cluster is not None:
            self.cluster_exists(cluster)
            rows = self.db.execute('SELECT body FROM events WHERE id>? AND cluster=? ORDER BY id LIMIT ?', (after, cluster, limit))
        else:
            rows = self.db.execute('SELECT body FROM events WHERE id>? ORDER BY id LIMIT ?', (after, limit))
        events = [json.loads(row[0]) for row in rows]
        return {'events': events, 'next': events[-1]['id'] if events else cursor}

    def compact(self, body):
        through = integer(body.get('through'))
        require(int(self.get_meta('floor')) <= through <= int(self.get_meta('cursor')), 409, 'conflict')
        self.db.execute('DELETE FROM events WHERE id<=?', (through,))
        self.set_meta('floor', through)
        return {'through': through}
