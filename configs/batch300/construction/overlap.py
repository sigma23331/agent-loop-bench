"""Retrieve overlap review pairs. Scores describe text similarity only."""
import re
from collections import Counter, defaultdict
from math import log
from pathlib import Path

STOP = set('this that from with should using class user when which will under into such their they also only other been description problem expected actual behavior request implement github test tests issue support provided need code library python function task please implementation example return default currently following summary method value values package overview additional repository error correctly incorrectly working fix missing failing broken steps fails reproducible'.split())


def tokens(text):
    return {t for t in re.findall(r'[a-z][a-z0-9_]{2,}', text.lower()) if t not in STOP}


def leaf(repo):
    return re.sub(r'[^a-z0-9]', '', repo.lower().split('/')[-1])


def audit(rows, train, old, old_root, package_dir):
    docs = []
    for item in train:
        docs.append(('train', item['task_id'], item['repo'], item['title']))
    for item in old:
        content = (old_root / item['task_path'] / 'instruction.md').read_text()
        if '<pr_description>' in content:
            content = content.split('<pr_description>', 1)[1]
        docs.append(('old', item['display_id'], item['repository'], content[:2100]))
    for item in rows:
        content = (package_dir(item) / 'instruction.md').read_text()
        docs.append(('new', item['display_id'], item['repository'], item['goal'] + ' ' + content[:2100]))
    terms = [tokens(d[3]) for d in docs]
    postings = defaultdict(set)
    freq = Counter()
    for i, bag in enumerate(terms):
        freq.update(bag)
        for token in bag:
            postings[token].add(i)
    weights = {t: log((len(docs) + 1) / (1 + f)) for t, f in freq.items()}
    mass = [sum(weights[t] for t in sorted(bag)) for bag in terms]
    records = []
    for i in range(len(train) + len(old), len(docs)):
        kind, key, repo, _ = docs[i]
        candidates = set()
        for t in terms[i]:
            candidates.update(postings[t])
        top = {}
        for j in sorted(candidates):
            side, target, _, _ = docs[j]
            if j == i:
                continue
            intersection = sum(weights[t] for t in sorted(terms[i] & terms[j]))
            union = mass[i] + mass[j] - intersection
            score = intersection / union if union else 0.0
            if side not in top or top[side]['weighted_jaccard'] < score:
                top[side] = {'id': target, 'weighted_jaccard': score}
        for match in top.values():
            match['weighted_jaccard'] = round(match['weighted_jaccard'], 4)
        peers = [[side, target] for j, (side, target, other, _) in enumerate(docs)
                 if j != i and leaf(other) == leaf(repo)]
        records.append({'id': key, 'highest_by_collection': top, 'same_repository_leaf': peers})
    return records
