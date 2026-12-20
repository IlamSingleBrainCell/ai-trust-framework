def within_limit(kind, used, ops):
    return used < ops["max_" + kind]


ADAPTERS = {"counter": within_limit}
