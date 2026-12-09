"""Quota calculations for the static release. Frozen historical tasks stay in the denominator."""
from collections import Counter
from hashlib import sha256

BANDS = ('easy', 'medium', 'hard')
PILOT_IDS = {'kevin1024_pytest-httpbin_pr80','posthog_drf-exceptions-hog_pr39'}
# Individual legacy change descriptions audited against the bug-repair delivery criterion.
REPAIRS = {'T05', 'T06', 'T07', 'T08', 'T09', 'T34', 'T49', 'T50'}


def old_form(row, view):
    if view[row['display_id']]['delivery_type'] == 'package_from_scratch':
        return 'D'
    if row['display_id'] in REPAIRS:
        return 'S'
    return 'other'


def allocate(candidates, old_counts, train_proportions, addition=200):
    """Match source mass first, then minimize squared tier deviations within a source."""
    by_source = {s: [r for r in candidates if r['pool'] == s] for s in ('D', 'S')}
    legacy = {s: sum(old_counts[s, band] for band in BANDS) for s in by_source}
    supported_total = addition + sum(legacy.values())
    low = max(0, addition - len(by_source['S']))
    high = min(addition, len(by_source['D']))
    if low > high:
        raise ValueError('Insufficient candidates for the requested count')
    d_count = min(range(low, high + 1), key=lambda n: abs(legacy['D'] + n - supported_total / 2))
    selected = []
    for source, quota in (('D', d_count), ('S', addition - d_count)):
        pool = list(by_source[source])
        target = {band: train_proportions[source][band] * (legacy[source] + quota) for band in BANDS}
        counts = {band: old_counts[source, band] for band in BANDS}
        repos = Counter()
        for _ in range(quota):
            def key(row):
                band = row['difficulty']
                return (counts[band] - target[band], repos[row['repository']], row['instance_id'] not in PILOT_IDS,
                        sha256(('batch300-v1:' + row['instance_id']).encode()).hexdigest())
            choice = min(pool, key=key)
            selected.append(choice)
            counts[choice['difficulty']] += 1
            repos[choice['repository']] += 1
            pool.remove(choice)
    return selected
