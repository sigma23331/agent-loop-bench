"""Wire-format conversion and address validation; no domain engine dependencies."""
from urllib.parse import quote, urlencode, urlsplit
from domain import Fault, array, configuration, integer, job_id, normalize_job, obj, require, text
from transport import RemoteError, request


def base_url(value):
    text(value)
    try:
        parsed = urlsplit(value)
        require(parsed.scheme == 'http' and bool(parsed.hostname) and parsed.port is not None)
        require(not parsed.query and not parsed.fragment and not parsed.username and not parsed.password)
        require(parsed.path in ('', '/'))
    except ValueError as exc:
        raise Fault(422) from exc
    return value.rstrip('/')


def canonical_id(value):
    return job_id(value)


def proxy_path(identity, suffix=''):
    canonical = job_id(identity)
    application = canonical.replace('job_', 'application_', 1)
    return f'/proxy/{application}/ws/v1/mapreduce/jobs' + suffix


def details_payload(value):
    jobs = array(obj(obj(value).get('jobs')).get('job'))
    require(len(jobs) == 1)
    return obj(jobs[0])


def live_job(identity, parts):
    detail = dict(parts['details'])
    require(job_id(detail.get('id')) == identity)
    conf_value = obj(obj(parts['conf']).get('conf')).get('property')
    conf = configuration(conf_value)
    if 'null/' in text(detail.get('name')) and conf['name']:
        detail['name'] = detail['name'].replace('null/', conf['name'] + '/', 1)
    counters = array(obj(obj(parts['counters']).get('jobCounters')).get('counterGroup'))
    normalized_counters = []
    for group in counters:
        obj(group)
        normalized_counters.append({'counterGroupName': group.get('counterGroupName'),
                                    'counter': group.get('counter')})
    tasks = array(obj(obj(parts['tasks']).get('tasks')).get('task'))
    detail.update(conf=conf_value, counters=normalized_counters, tasks=tasks)
    detail['flowID'] = conf['flags'].get('cascading.flow.id', '')
    return detail


def archive_job(value, cluster, now):
    """Preserve the old archive schema's CPU totals and declared logical counts."""
    raw = obj(value)
    props = obj(raw.get('job_properties'))
    require(all(isinstance(k, str) and k and isinstance(v, str) for k, v in props.items()))
    state = raw.get('outcome')
    state = 'SUCCEEDED' if state == 'SUCCESS' else state
    tasks, counters, overrides = [], {}, {}
    for family, kind, singular in [('map', 'MAP', 'Map'), ('reduce', 'REDUCE', 'Reduce')]:
        values = array(raw.get(family + '_tasks'))
        for index, task in enumerate(values):
            obj(task)
            status = task.get('task_status')
            tasks.append({'id': f'{family}-{index}', 'type': kind,
                          'state': 'SUCCEEDED' if status == 'SUCCESS' else status,
                          'startTime': task.get('launch_date'), 'finishTime': task.get('finish_date')})
        total = integer(raw.get('total_' + family + 's'))
        require(total >= len(values))
        overrides[family + 'sTotal'] = total
        overrides[family + 'Progress'] = 1.0
        overrides[family + 'sPending'] = 0
        overrides[family + 'sRunning'] = 0
        numbers = obj(raw.get(family + '_counters'))
        overrides[family + 'sTotalTime'] = integer(numbers.get('CPU_MILLISECONDS', 0))
        for key, value in numbers.items():
            text(key)
            number = integer(value)
            name = key
            if 'BYTES_READ' in key or 'BYTES_WRITTEN' in key:
                name = 'FileSystemCounter.' + key
            elif key == 'REDUCE_SHUFFLE_BYTES' or 'PUT_RECORDS' in key:
                name = 'TaskCounter.' + key
            counter = counters.setdefault(name, {'name': name, 'total': 0, 'map': 0, 'reduce': 0})
            counter['total'] += number
            counter[family] += number
    converted = {'id': raw.get('job_id'), 'name': raw.get('job_name'), 'user': raw.get('user'),
                 'state': state, 'startTime': raw.get('submit_date'), 'finishTime': raw.get('finish_date'),
                 'conf': [{'name': k, 'value': v} for k, v in props.items()], 'tasks': tasks,
                 'flowID': props.get('cascading.flow.id', '')}
    job = normalize_job(converted, cluster, 'history', now)
    job['details'].update(overrides)
    job['counters'] = [counters[key] for key in sorted(counters)]
    return job


def object_path(key):
    return '/objects/' + quote(key, safe='/')


def fs_path(operation, path):
    return '/' + operation + '?' + urlencode({'path': path})
