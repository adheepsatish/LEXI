from time import monotonic


def elapsed_ms(timestamp):
    return round((monotonic() - timestamp) * 1000, 2)
