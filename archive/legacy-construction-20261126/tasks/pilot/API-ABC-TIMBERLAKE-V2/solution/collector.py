"""Durable incremental acquisition: each remote response and next stage commit together."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import re
import time
from urllib.parse import urlencode
from domain import Fault, TERMINAL, array, configuration, counters, integer, job_id, normalize_job, obj, require, text
from history import history_job
from store import encode, command_view
from upstream import (RemoteError, archive_job, base_url, canonical_id, details_payload,
                      fs_path, live_job, object_path, proxy_path, request)

LANE_FIELDS = ('stage', 'nextAttempt', 'attempts', 'lastError', 'nextPoll', 'queue', 'index',
               'parts', 'gathered', 'observedAt', 'historyQueue', 'historyIndex',
               'histPath', 'confPath', 'historyDocument')


class Collectors:
    def __init__(self, store):
        self.store = store
        self.db = store.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS collectors (cluster TEXT PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS acquisition_cache
                (cluster TEXT,id TEXT,body TEXT,PRIMARY KEY(cluster,id));
        ''')

    def get(self, cluster):
        row = self.db.execute('SELECT body FROM collectors WHERE cluster=?', (cluster,)).fetchone()
        require(row is not None, 404, 'not_found')
        return json.loads(row[0])

    def save(self, c):
        self.db.execute('INSERT OR REPLACE INTO collectors VALUES (?,?)', (c['cluster'], encode(c)))

    def exists(self, cluster):
        return self.db.execute('SELECT 1 FROM collectors WHERE cluster=?', (cluster,)).fetchone() is not None

    def configure(self, cluster, body):
        self.store.cluster_exists(cluster)
        require(not self.exists(cluster), 409, 'conflict')
        obj(body)
        required = ('rmURL', 'historyURL', 'proxyURL', 'fsURL', 'archiveURL')
        config = {key: base_url(body.get(key)) for key in required}
        for key, default in [('publicRMURL', config['rmURL']), ('publicHistoryURL', config['historyURL'])]:
            config[key] = base_url(body.get(key, default))
        for key, default, low, high in [('pollInterval', 5000, 1, 86400000),
                                      ('retryBase', 10, 1, 10000), ('retryMax', 1000, 1, 60000),
                                      ('jobLimit', 5000, 1, 10000), ('fullDataDuration', 86400000, 0, 604800000)]:
            config[key] = integer(body.get(key, default), low, high)
        require(config['retryMax'] >= config['retryBase'])
        for key, default in [('historyDir', '/history/done'), ('logsDir', '/logs'),
                             ('jobsPrefix', 'jobs'), ('flowPrefix', 'flows')]:
            config[key] = text(body.get(key, default))
        for key in ('historyDir', 'logsDir'):
            require(config[key].startswith('/') and '..' not in config[key].split('/'))
        auto = body.get('auto', True)
        require(type(auto) is bool)
        config['auto'] = auto
        c = {'cluster': cluster, 'config': config, 'stage': 'logs', 'nextAttempt': 0,
             'attempts': 0, 'lastError': None, 'cycle': 0, 'nextPoll': 0,
             'backfillDone': False, 'lastSeen': {}, 'live': {}}
        c['lane'] = 'live'
        c['parked'] = {'stage': 'listHistory', 'nextAttempt': 0, 'attempts': 0,
                       'lastError': None, 'nextPoll': 0}
        self.save(c)
        return 201, self.status(c)

    def status(self, c):
        result = {key: deepcopy(c[key]) for key in ('cluster', 'config', 'stage', 'nextAttempt',
                                                   'attempts', 'lastError', 'cycle', 'nextPoll', 'backfillDone', 'lane')}
        other = 'history' if c['lane'] == 'live' else 'live'
        result['lanes'] = {c['lane']: {k:c[k] for k in LANE_FIELDS[:5]},
                           other: {k:c['parked'][k] for k in LANE_FIELDS[:5]}}
        return result

    def ready(self, state, now):
        return now >= state['nextAttempt'] and (state['stage'] != 'idle' or now >= state['nextPoll'])

    def switch_lane(self, c, now):
        active = {key: c[key] for key in LANE_FIELDS if key in c}
        parked = c['parked']
        for key in LANE_FIELDS:
            c.pop(key, None)
        c.update(parked)
        c['parked'] = active
        c['lane'] = 'history' if c['lane'] == 'live' else 'live'
        if c['stage'] == 'idle' and self.ready(c, now):
            c['stage'] = 'listLive' if c['lane'] == 'live' else 'listHistory'

    def schedule(self, c, now):
        other_ready = self.ready(c['parked'], now)
        if c['lane'] == 'history' and c.get('historyTurn') and self.ready(c, now):
            c['historyTurn'] = False
            return
        if other_ready and (c['lane'] == 'history' or not self.ready(c, now) or c['attempts'] > 0):
            self.switch_lane(c, now)

    def decorate(self, c, job):
        cfg = c['config']
        identity = job['details']['id']
        job['resourceManagerUrl'] = cfg['publicRMURL'] + '/cluster/app/' + identity.replace('job_', 'application_', 1)
        job['jobHistoryUrl'] = cfg['publicHistoryURL'] + '/jobhistory/job/' + identity
        return job

    def ingest(self, c, source, jobs, now, prepared=False):
        row = self.db.execute('SELECT max(sequence) FROM receipts WHERE cluster=? AND source=?', (c['cluster'], source)).fetchone()
        sequence = (row[0] or 0) + 1
        def normalize(raw, cluster, selected_source, observed):
            value = deepcopy(raw) if prepared else normalize_job(raw, cluster, selected_source, observed)
            return self.decorate(c, value)
        return self.store.batch(c['cluster'], {'source': source, 'sequence': sequence,
                                'now': now, 'jobs': jobs}, normalizer=normalize)

    def fail(self, c, now, error, address=None):
        if address:
            c['config'][address[0]] = address[1]
        c['attempts'] += 1
        delay = min(c['config']['retryMax'], c['config']['retryBase'] * (2 ** min(c['attempts'] - 1, 20)))
        c['nextAttempt'] = now + delay
        c['lastError'] = str(error)
        self.save(c)

    def success(self, c):
        c.update(attempts=0, nextAttempt=0, lastError=None)

    def step(self, cluster, body):
        now = integer(obj(body).get('now'))
        c = self.get(cluster)
        self.schedule(c, now)
        if not self.ready(c, now):
            return self.status(c)
        before = deepcopy(c)
        self.db.execute('SAVEPOINT acquire_step')
        try:
            c['lastNow'] = now
            self.success(c)
            self.advance(c, now)
            self.save(c)
            self.db.execute('RELEASE acquire_step')
        except (RemoteError, Fault, ValueError, KeyError, TypeError) as exc:
            self.db.execute('ROLLBACK TO acquire_step')
            self.db.execute('RELEASE acquire_step')
            address = None
            if isinstance(exc, RemoteError) and exc.standby and before['stage'] in ('listLive', 'details'):
                address = ('rmURL' if before['stage'] == 'listLive' else 'proxyURL', exc.standby)
            if isinstance(exc, Fault) and before['stage'] == 'readHistoryConf':
                before['stage'] = 'discover'
            self.fail(before, now, exc.code if isinstance(exc, Fault) else exc, address)
            c = before
        return self.status(c)

    def advance(self, c, now):
        cfg, cluster = c['config'], c['cluster']
        stage = c['stage']
        if stage == 'idle':
            c['stage'] = 'listLive' if c['lane'] == 'live' else 'listHistory'
            stage = c['stage']
        if stage == 'logs':
            _, value = request(cfg['fsURL'], fs_path('list', cfg['logsDir']))
            array(obj(value).get('entries'))
            c['stage'] = 'listLive'
        elif stage == 'listLive':
            _, value = request(cfg['rmURL'], '/ws/v1/cluster/apps/?states=running,submitted,accepted,new')
            jobs = array(obj(obj(value).get('apps')).get('app'))
            ids = [canonical_id(obj(job).get('id')) for job in jobs]
            require(len(ids) == len(set(ids)))
            c.update(queue=sorted(ids), index=0, parts={}, gathered=[], observedAt=now)
            if ids:
                c['stage'] = 'details'
            else:
                self.commit_live(c)
        elif stage in ('details', 'conf', 'counters', 'tasks'):
            identity = c['queue'][c['index']]
            suffix = '' if stage == 'details' else '/' + identity + '/' + stage
            base = cfg['rmURL'] if stage == 'conf' else cfg['proxyURL']
            _, value = request(base, proxy_path(identity, suffix))
            if stage == 'details':
                value = details_payload(value)
                require(job_id(value.get('id')) == identity)
                normalize_job(value, cluster, 'live', c['observedAt'])
            elif stage == 'conf':
                configuration(obj(obj(value).get('conf')).get('property'))
            elif stage == 'counters':
                counters(obj(obj(value).get('jobCounters')).get('counterGroup'))
            c['parts'][stage] = value
            if stage != 'tasks':
                c['stage'] = {'details': 'conf', 'conf': 'counters', 'counters': 'tasks'}[stage]
            else:
                c['gathered'].append(live_job(identity, c['parts']))
                c['index'] += 1
                c['parts'] = {}
                if c['index'] < len(c['queue']):
                    c['stage'] = 'details'
                else:
                    self.commit_live(c)
        elif stage == 'listHistory':
            window = 604800000 if not c['backfillDone'] else max(60000, 2 * cfg['pollInterval'])
            path = '/ws/v1/history/mapreduce/jobs?' + urlencode({'finishedTimeBegin': max(0, now - window)})
            _, value = request(cfg['historyURL'], path)
            jobs = array(obj(obj(value).get('jobs')).get('job'))
            rows = []
            seen = set()
            for item in jobs:
                obj(item)
                identity = job_id(item.get('id'))
                require(identity not in seen)
                seen.add(identity)
                integer(item.get('startTime'))
                integer(item.get('finishTime'), 1)
                rows.append(item)
            rows.sort(key=lambda item: (-item['startTime'], job_id(item['id'])))
            c.update(historyQueue=rows[:cfg['jobLimit']], historyIndex=0)
            if c['historyQueue']:
                c['stage'] = 'discover'
            else:
                self.finish_cycle(c, now)
        elif stage == 'discover':
            item = c['historyQueue'][c['historyIndex']]
            identity = job_id(item['id'])
            date = datetime.fromtimestamp(item['finishTime'] / 1000, timezone.utc)
            serial = int(identity.rsplit('_', 1)[1]) // 1000
            directory = cfg['historyDir'] + date.strftime('/%Y/%m/%d/') + f'{serial:06d}'
            _, listing = request(cfg['fsURL'], fs_path('list', directory))
            entries = array(obj(listing).get('entries'))
            names = []
            for item in entries:
                name = text(obj(item).get('name'))
                require('/' not in name and name not in ('.', '..'))
                if name.startswith(identity + '_') or name.startswith(identity + '.'):
                    names.append(name)
            hist = sorted(n for n in names if n.endswith('.jhist'))
            conf = sorted(n for n in names if n.endswith('conf.xml'))
            require(len(hist) == 1 and len(conf) == 1)
            c.update(histPath=directory + '/' + hist[0], confPath=directory + '/' + conf[0], stage='readHistory')
        elif stage == 'readHistory':
            _, value = request(cfg['fsURL'], fs_path('open', c['histPath']), raw=True)
            c.update(historyDocument=value, stage='readHistoryConf')
        elif stage == 'readHistoryConf':
            _, conf = request(cfg['fsURL'], fs_path('open', c['confPath']), raw=True)
            raw = history_job({'history': c['historyDocument'], 'conf': conf})
            expected = job_id(c['historyQueue'][c['historyIndex']]['id'])
            require(raw['id'] == expected)
            raw['flowID'] = configuration(conf)['flags'].get('cascading.flow.id', '')
            self.ingest(c, 'history', [raw], now)
            self.cache_put(c, expected, {'kind': 'history', 'historyPath': c['histPath'], 'confPath': c['confPath'],
                                        'payload': {'history': c['historyDocument'], 'conf': conf}}, now)
            c.pop('historyDocument', None)
            c['historyIndex'] += 1
            if c['historyIndex'] < len(c['historyQueue']):
                c['stage'] = 'discover'
            else:
                self.finish_cycle(c, now)

    def commit_live(self, c):
        now, cfg = c['observedAt'], c['config']
        current = {job_id(raw['id']): raw for raw in c['gathered']}
        for identity in current:
            c['lastSeen'][identity] = now
        for identity, raw in c['live'].items():
            if identity not in current and now - c['lastSeen'][identity] < 30 * cfg['pollInterval']:
                current[identity] = raw
        c['live'] = current
        self.ingest(c, 'live', list(current.values()), now)
        c.update(stage='idle', nextPoll=now + cfg['pollInterval'])
        self.switch_lane(c, c['lastNow'])
        c['historyTurn'] = True

    def finish_cycle(self, c, now):
        c.update(stage='idle', nextPoll=now + c['config']['pollInterval'],
                 cycle=c['cycle'] + 1, backfillDone=True)
        self.trim(c, now)

    def cache(self, cluster):
        return [json.loads(row[0]) for row in self.db.execute(
            'SELECT body FROM acquisition_cache WHERE cluster=? ORDER BY id', (cluster,))]

    def cache_put(self, c, identity, entry, now):
        entry.update(id=identity, lastAccess=now, full=True)
        self.db.execute('INSERT OR REPLACE INTO acquisition_cache VALUES (?,?,?)',
                        (c['cluster'], identity, encode(entry)))
        self.trim(c, now, protect=identity)

    def cache_save(self, cluster, entry):
        self.db.execute('UPDATE acquisition_cache SET body=? WHERE cluster=? AND id=?',
                        (encode(entry), cluster, entry['id']))

    def trim(self, c, now, protect=None):
        entries = self.cache(c['cluster'])
        full = sorted((e for e in entries if e['full']), key=lambda e: (-e['lastAccess'], e['id']))
        keep = {e['id'] for e in full[:c['config']['jobLimit']]}
        for entry in full:
            job = self.store.job(c['cluster'], entry['id'])
            old = now - job['details']['finishTime'] > c['config']['fullDataDuration']
            if entry['id'] not in keep or old and entry['id'] != protect:
                entry.update(full=False, payload=None)
                self.cache_save(c['cluster'], entry)

    def rehydrate(self, cluster, identity, now):
        identity = job_id(identity)
        c = self.get(cluster)
        self.trim(c, now, protect=identity)
        entries = {e['id']: e for e in self.cache(cluster)}
        if identity not in entries:
            return
        entry = entries[identity]
        if not entry['full']:
            try:
                if entry['kind'] == 'history':
                    _, document = request(c['config']['fsURL'], fs_path('open', entry['historyPath']), raw=True)
                    _, conf = request(c['config']['fsURL'], fs_path('open', entry['confPath']), raw=True)
                    require(history_job({'history': document, 'conf': conf})['id'] == identity)
                    entry['payload'] = {'history': document, 'conf': conf}
                else:
                    _, data = request(c['config']['archiveURL'], object_path(entry['key']))
                    require(archive_job(data, cluster, now)['details']['id'] == identity)
                    entry['payload'] = data
                entry['full'] = True
            except (RemoteError, Fault) as exc:
                raise Fault(502, 'reload_failed') from exc
        entry['lastAccess'] = now
        self.cache_put(c, identity, entry, now)

    def archive_get(self, cluster, identity, now):
        c = self.get(cluster)
        identity = job_id(identity)
        key = c['config']['jobsPrefix'] + '/' + identity + '.json'
        try:
            _, data = request(c['config']['archiveURL'], object_path(key))
            job = archive_job(data, cluster, now)
            require(job['details']['id'] == identity)
            self.ingest(c, 'history', [job], now, prepared=True)
            self.cache_put(c, identity, {'kind': 'archive', 'key': key, 'payload': data}, now)
        except (RemoteError, Fault) as exc:
            raise Fault(502, 'archive_failed') from exc
        return self.store.job(cluster, identity)

    def flow_ids(self, cluster, flow):
        c = self.get(cluster)
        prefix = c['config']['flowPrefix'] + '/' + text(flow) + '/'
        try:
            _, data = request(c['config']['archiveURL'], '/objects?' + urlencode({'prefix': prefix}))
            keys = array(obj(data).get('keys'))
            result = set()
            for key in keys:
                text(key)
                require(key.startswith(prefix) and '/' not in key[len(prefix):] and key.endswith('.json'))
                result.add(job_id(key[len(prefix):-5]))
            return sorted(result)
        except (RemoteError, Fault) as exc:
            raise Fault(502, 'archive_failed') from exc

    def legacy_get(self, cluster, identity, now):
        identity = job_id(identity)
        try:
            job = self.store.job(cluster, identity)
        except Fault as exc:
            if exc.status != 404:
                raise
            c = self.get(cluster)
            key = c['config']['jobsPrefix'] + '/' + identity + '.json'
            try:
                _, data = request(c['config']['archiveURL'], object_path(key))
                result = archive_job(data, cluster, now)
                require(result['details']['id'] == identity)
                return self.decorate(c, result)
            except (RemoteError, Fault) as error:
                raise Fault(502, 'archive_failed') from error
        self.rehydrate(cluster, identity, now)
        return job

    def legacy_jobs(self):
        selected = self.store.selected()
        result = []
        for cluster in sorted({j['cluster'] for j in selected}):
            jobs = [j for j in selected if j['cluster'] == cluster]
            if self.exists(cluster):
                limit = self.get(cluster)['config']['jobLimit']
                successful = sorted((j for j in jobs if j['details']['state'] == 'SUCCEEDED'),
                                    key=lambda j: (-j['details']['finishTime'], j['details']['id']))
                retained = {j['details']['id'] for j in successful[:limit]}
                jobs = [j for j in jobs if j['details']['state'] != 'SUCCEEDED' or j['details']['id'] in retained]
            result.extend(jobs)
        return result

    def dispatch(self, identity, body):
        command = self.store.command(identity)
        now = integer(body.get('now'))
        generation = integer(body.get('generation'), 1)
        owner = text(body.get('owner'))
        digest_body = {'owner': owner, 'generation': generation, 'now': now, 'outcome': 'accepted'}
        previous = self.db.execute('SELECT response FROM acknowledgements WHERE id=? AND generation=?',
                                   (identity, generation)).fetchone()
        if previous:
            return self.store.acknowledge(identity, digest_body)
        require(command['state'] == 'LEASED' and command['owner'] == owner
                and command['generation'] == generation and command['claimStart'] <= now < command['expiresAt'], 409)
        c = self.get(command['cluster'])
        path = '/ws/v1/cluster/apps/' + command['applicationId'] + '/state?' + urlencode({'user.name': command['user']})
        try:
            status, _ = request(c['config']['rmURL'], path, 'PUT', {'state': 'KILLED'}, 'kill-' + identity)
            require(status == 202)
        except (RemoteError, Fault) as exc:
            raise Fault(502, 'kill_failed') from exc
        result = self.store.acknowledge(identity, digest_body)
        job = self.store.job(command['cluster'], command['jobId'])
        updated = deepcopy(job)
        updated.pop('revision', None)
        detail = updated['details']
        detail.update(state='KILLED', finishTime=max(now, detail['startTime']))
        for family, singular in [('maps', 'Map'), ('reduces', 'Reduce')]:
            detail['killed' + singular + 'Attempts'] += detail[family + 'Running']
            detail[family + 'Running'] = 0
            for pair in updated['tasks'][family]:
                if pair[0] >= 0 and pair[1] == 0:
                    pair[1] = max(now, pair[0])
        updated.update(source='history', observedAt=now)
        self.ingest(c, 'history', [updated], now, prepared=True)
        return result

    def background(self):
        while True:
            now = int(time.time() * 1000)
            with self.store.lock:
                names = [row[0] for row in self.db.execute('SELECT cluster FROM collectors ORDER BY cluster')]
            for cluster in names:
                with self.store.lock:
                    with self.db:
                        if self.get(cluster)['config']['auto']:
                            self.step(cluster, {'now': now})
                    self.store.changed.notify_all()
            time.sleep(.05)
