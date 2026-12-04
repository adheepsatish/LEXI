from time import monotonic


def verify_slot(store, timestamp, card, timeout):
    deadline = monotonic() + timeout
    while (remaining := deadline - monotonic()) > 0:
        newer = store.wait_after(timestamp, remaining)
        if newer is None:
            break
        if newer.match_active and any(c.slot == card.slot and c.name != card.name for c in newer.hand):
            return True
        timestamp = newer.timestamp
    return False
