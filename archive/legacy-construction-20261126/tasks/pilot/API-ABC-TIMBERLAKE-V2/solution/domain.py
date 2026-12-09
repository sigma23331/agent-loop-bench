"""Validation, Hadoop normalization, task timing, and flow graph projections."""
from copy import deepcopy
import heapq
import re
import xml.etree.ElementTree as ET

TERMINAL = {'SUCCEEDED', 'FAILED', 'KILLED'}
JOB_STATES = TERMINAL | {'NEW', 'ACCEPTED', 'RUNNING'}
TASK_STATES = TERMINAL | {'SCHEDULED', 'RUNNING'}


class Fault(Exception):
    def __init__(self, status, code='invalid'):
        self.status = status
        self.code = code


def require(condition, status=422, code='invalid'):
    if not condition:
        raise Fault(status, code)


def integer(value, minimum=0, maximum=None):
    require(type(value) is int and value >= minimum)
    require(maximum is None or value <= maximum)
    return value


def text(value, empty=False):
    require(isinstance(value, str) and (empty or bool(value)))
    return value


def array(value):
    require(isinstance(value, list))
    return value


def obj(value):
    require(isinstance(value, dict))
    return value


def job_id(value):
    text(value)
    match = re.fullmatch(r'(?:job|application)_([0-9]+)_([0-9]+)', value)
    require(match is not None)
    return 'job_' + match[1] + '_' + match[2]


def time_fields(record):
    start = integer(record.get('startTime'))
    finish = integer(record.get('finishTime'))
    require(finish == 0 or finish >= start)
    return start, finish


def configuration(value):
    if isinstance(value, str):
        try:
            root = ET.fromstring(value)
            require(root.tag == 'configuration')
            entries = []
            for prop in root:
                require(prop.tag == 'property')
                name = prop.find('name')
                val = prop.find('value')
                require(name is not None and val is not None)
                entries.append({'name': name.text or '', 'value': val.text or ''})
        except ET.ParseError as exc:
            raise Fault(422) from exc
    else:
        entries = array(value)
    flags = {}
    for entry in entries:
        obj(entry)
        flags[text(entry.get('name'))] = text(entry.get('value'), empty=True)
    names = {
        'input': 'mapreduce.input.fileinputformat.inputdir',
        'output': 'mapreduce.output.fileoutputformat.outputdir',
        'scaldingSteps': 'scalding.step.descriptions',
        'name': 'cascading.app.name',
    }
    result = {'flags': flags}
    result.update({key: flags.get(prop, '') for key, prop in names.items()})
    return result


def counters(value):
    result = {}
    fields = [('total', 'totalCounterValue'), ('map', 'mapCounterValue'), ('reduce', 'reduceCounterValue')]
    for group in array(value):
        obj(group)
        name = text(group.get('counterGroupName')).split('.')[-1]
        require(bool(name))
        for counter in array(group.get('counter')):
            obj(counter)
            key = name + '.' + text(counter.get('name'))
            item = result.setdefault(key, {'name': key, 'total': 0, 'map': 0, 'reduce': 0})
            for output, source in fields:
                item[output] += integer(counter.get(source))
    return [result[key] for key in sorted(result)]


def attempts_and_counts(tasks, now):
    result = {'maps': [], 'reduces': [], 'errors': {}}
    counts = {}
    task_ids = set()
    attempt_ids = set()
    for prefix, singular in [('maps', 'map'), ('reduces', 'reduce')]:
        for suffix in ('Total', 'Completed', 'Pending', 'Running', 'TotalTime'):
            counts[prefix + suffix] = 0
        counts['failed' + singular.capitalize() + 'Attempts'] = 0
        counts['killed' + singular.capitalize() + 'Attempts'] = 0
        counts[singular + 'Progress'] = 0
    for task in array(tasks):
        obj(task)
        identity = text(task.get('id'))
        require(identity not in task_ids)
        task_ids.add(identity)
        require(task.get('type') in ('MAP', 'REDUCE'))
        require(isinstance(task.get('state'), str) and task['state'] in TASK_STATES)
        time_fields(task)
        prefix, singular = ('maps', 'Map') if task['type'] == 'MAP' else ('reduces', 'Reduce')
        counts[prefix + 'Total'] += 1
        for state, suffix in [('SUCCEEDED', 'Completed'), ('SCHEDULED', 'Pending'), ('RUNNING', 'Running')]:
            counts[prefix + suffix] += int(task['state'] == state)
        attempts = array(task.get('attempts', [])) or [task]
        for attempt in attempts:
            obj(attempt)
            aid = text(attempt.get('id'))
            require(aid not in attempt_ids)
            attempt_ids.add(aid)
            require(isinstance(attempt.get('state'), str) and attempt['state'] in TASK_STATES)
            start, finish = time_fields(attempt)
            if attempt['state'] == 'SCHEDULED':
                start = -1
            duration = 0 if start == -1 else max(0, (finish or max(start, now)) - start)
            counts[prefix + 'TotalTime'] += duration
            counts['failed' + singular + 'Attempts'] += int(attempt['state'] == 'FAILED')
            counts['killed' + singular + 'Attempts'] += int(attempt['state'] == 'KILLED')
            result[prefix].append([start, finish, aid])
            hostname = text(attempt.get('hostname', ''), empty=True)
            error = text(attempt.get('error', ''), empty=True)
            if error:
                result['errors'].setdefault(error, []).append({'id': aid, 'hostname': hostname, 'type': task['type']})
    for prefix, singular in [('maps', 'map'), ('reduces', 'reduce')]:
        total = counts[prefix + 'Total']
        counts[singular + 'Progress'] = counts[prefix + 'Completed'] / total if total else 0
        result[prefix].sort(key=lambda pair: (pair[0], pair[1], pair[2]))
    for entries in result['errors'].values():
        entries.sort(key=lambda item: item['id'])
    return result, counts


def normalize_job(raw, cluster, source, now):
    obj(raw)
    identity = job_id(raw.get('id'))
    start, finish = time_fields(raw)
    state = raw.get('state')
    require(isinstance(state, str) and state in JOB_STATES)
    require(source != 'history' or state in TERMINAL and finish > 0)
    flow = text(raw.get('flowID', ''), empty=True)
    parents = [job_id(value) for value in array(raw.get('parents', []))]
    require(len(parents) == len(set(parents)))
    task_data, counts = attempts_and_counts(raw.get('tasks', []), now)
    details = {'id': identity, 'name': text(raw.get('name')), 'user': text(raw.get('user')),
               'state': state, 'startTime': start, 'finishTime': finish, **counts}
    return {'cluster': cluster, 'source': source, 'observedAt': now, 'details': details,
            'conf': configuration(raw.get('conf', [])), 'counters': counters(raw.get('counters', [])),
            'tasks': task_data, 'flowID': flow, 'parents': sorted(parents)}


def sampled_tasks(job, limit=500):
    result = deepcopy(job['tasks'])
    now = job['observedAt']
    for family in ('maps', 'reduces'):
        pairs = result[family]
        selected = pairs
        if len(pairs) > limit:
            selected = []
            for window in range(limit):
                group = pairs[window * len(pairs) // limit:(window + 1) * len(pairs) // limit]
                def preference(pair):
                    start, finish, identity = pair
                    duration = 0 if start == -1 else max(0, (finish or max(start, now)) - start)
                    return -duration, start, finish, identity
                selected.append(min(group, key=preference))
        result[family] = [pair[:2] for pair in selected]
    return result


def public_job(job):
    result = deepcopy(job)
    result['tasks'] = sampled_tasks(job)
    return result


def flow_view(jobs, cluster, flow):
    members = {job['details']['id']: job for job in jobs
               if job['cluster'] == cluster and job['flowID'] == flow}
    require(bool(members), 404, 'not_found')
    children = {identity: [] for identity in members}
    degree = {identity: 0 for identity in members}
    missing = set()
    for identity, job in members.items():
        for parent in job['parents']:
            if parent in members:
                degree[identity] += 1
                children[parent].append(identity)
            else:
                missing.add(parent)
    ready = [identity for identity, count in degree.items() if count == 0]
    heapq.heapify(ready)
    order = []
    paths = {}
    while ready:
        identity = heapq.heappop(ready)
        order.append(identity)
        job = members[identity]
        detail = job['details']
        duration = max(0, (detail['finishTime'] or job['observedAt']) - detail['startTime'])
        candidates = [(paths[parent][0] + duration, paths[parent][1] + [identity])
                      for parent in job['parents'] if parent in members]
        paths[identity] = min(candidates, key=lambda item: (-item[0], item[1])) if candidates else (duration, [identity])
        for child in children[identity]:
            degree[child] -= 1
            if degree[child] == 0:
                heapq.heappush(ready, child)
    require(len(order) == len(members), 422, 'cycle')
    duration, path = min(paths.values(), key=lambda item: (-item[0], item[1]))
    states = {job['details']['state'] for job in members.values()}
    state = 'SUCCEEDED'
    if 'FAILED' in states:
        state = 'FAILED'
    elif 'KILLED' in states:
        state = 'KILLED'
    elif not states <= TERMINAL:
        state = 'RUNNING'
    return {'cluster': cluster, 'flowID': flow, 'order': order, 'missingParents': sorted(missing),
            'state': state, 'criticalPath': path, 'criticalDuration': duration}
