"""Local candidate search and deterministic, threshold-constrained clustering."""
from collections import defaultdict

import numpy as np

POPCOUNT = np.array([i.bit_count() for i in range(256)], dtype=np.uint8)


def discover(rows, checkpoint=lambda: None, owners=None):
    """Search all vectors and hashes in blocks. Bound the verification shortlist per photo."""
    if len(rows) < 2:
        return
    n = len(rows)
    phash = np.array([int(row["phash"], 16) for row in rows], np.uint64)
    dhash = np.array([int(row["dhash"], 16) for row in rows], np.uint64)
    vectors = np.zeros((n, 384), dtype=np.float32)
    for i, row in enumerate(rows):
        if row["embedding"]:
            vectors[i] = np.frombuffer(row["embedding"], "<f4")
    hashes = np.array([row["content_hash"] for row in rows])
    times = np.array([row["capture_time"] if row["capture_time"] is not None else np.nan for row in rows])
    domains = np.array([row["domain"] for row in rows])
    sweep = range(n) if owners is None else [i for i, row in enumerate(rows) if row["session_id"] in owners]
    for start in range(0, len(sweep), 64):
        checkpoint()
        indices = np.asarray(sweep[start:start+64])
        cosine = vectors[indices] @ vectors.T
        for offset, i in enumerate(indices):
            checkpoint()
            same = hashes == hashes[i]
            p = POPCOUNT[np.bitwise_xor(phash[i], phash).view(np.uint8).reshape(n, 8)].sum(axis=1)
            d = POPCOUNT[np.bitwise_xor(dhash[i], dhash).view(np.uint8).reshape(n, 8)].sum(axis=1)
            visual = cosine[offset]
            visual[same] = -1
            p[same] = d[same] = 128
            close = np.flatnonzero((domains == domains[i]) & (np.abs(times-times[i]) <= 3_000_000) & ~same)
            if n <= 16:
                candidates = set(np.flatnonzero(~same))
            else:
                # Strong results expand the shortlist. No hash condition is applied to vector candidates.
                candidates = set()
                for values, eligible, strong in ((-visual, visual >= .68, visual >= .92),
                                                   (p, p <= 19, p <= 7), (d, d <= 17, d <= 6)):
                    limit = min(n-1, 12 + min(20, int(strong.sum())))
                    eligible_ids = np.flatnonzero(eligible)
                    ranked = eligible_ids[np.argsort(values[eligible_ids], kind="stable")[:limit]]
                    candidates.update(ranked)
                candidates.update(sorted(close, key=lambda j: (abs(times[j]-times[i]), j))[:8])
            yield int(i), sorted(candidates)


def cluster(edges, threshold, checkpoint=lambda: None):
    """Build disjoint cliques by merging the strongest eligible edges first."""
    neighbors = defaultdict(set)
    ranked = []
    for (a, b), score in edges.items():
        if score >= threshold:
            neighbors[a].add(b)
            neighbors[b].add(a)
            ranked.append((-score, a, b))
    groups, owners = {}, {}
    for index, (_, a, b) in enumerate(sorted(ranked)):
        if index % 256 == 0:
            checkpoint()
        left, right = owners.get(a, a), owners.get(b, b)
        if left == right:
            continue
        first, second = groups.get(left, {a}), groups.get(right, {b})
        if not all(second <= neighbors[photo] for photo in first):
            continue
        leader = min(left, right)
        members = first | second
        groups.pop(left, None)
        groups.pop(right, None)
        groups[leader] = members
        for photo in members:
            owners[photo] = leader
    return [sorted(members) for _, members in sorted(groups.items())]
