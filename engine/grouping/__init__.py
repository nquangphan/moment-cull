"""Group ordered photos within comparable clock domains."""
import numpy as np


def group(photos, seconds, cuts=(), joins=(), smart=False):
    cuts = set(cuts)
    positions = {photo["id"]: i for i, photo in enumerate(photos)}
    override_delta = {}
    for left, right in joins:
        a, b = positions.get(left), positions.get(right)
        if a is None or b is None or a >= b or photos[a]["domain"] != photos[b]["domain"]:
            continue
        override_delta[a+1] = override_delta.get(a+1, 0) + 1
        override_delta[b+1] = override_delta.get(b+1, 0) - 1
    groups, unknown = [], []
    previous = None
    manual_interval = 0
    for i,item in enumerate(photos):
        manual_interval += override_delta.get(i, 0)
        if item["capture_time"] is None:
            unknown.append(item)
            continue
        split = not previous or item["domain"] != previous["domain"]
        if not split:
            delta = (item["capture_time"] - previous["capture_time"]) / 1e6
            split = item["id"] in cuts or (not manual_interval and delta > seconds)
            if not split and not manual_interval and smart and delta >= 0.5:
                a, b = previous.get("embedding"), item.get("embedding")
                if a and b:
                    split = np.dot(np.frombuffer(a, dtype="<f4"), np.frombuffer(b, dtype="<f4")) < .57
        if split:
            groups.append([])
        groups[-1].append(item)
        previous = item
    if unknown:
        group_items = []
        for item in unknown:
            if group_items and item["id"] in cuts:
                groups.append(group_items)
                group_items = []
            group_items.append(item)
        groups.append(group_items)
    return groups
