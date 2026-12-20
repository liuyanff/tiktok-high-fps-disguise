STATUS_GROUPS = {
    'queued': 'active',
    'running': 'active',
    'canceling': 'active',
    'done': 'done',
    'failed': 'failed',
    'canceled': 'failed',
}


def query_jobs(records, *, query='', status='all', kind='all', limit=30, offset=0):
    counts = dict(all=0, active=0, done=0, failed=0)
    if status not in counts or kind not in {'all', 'frames', 'enhance', 'interpolate'}:
        raise ValueError('任务状态或类型无效')
    if not 1 <= limit <= 200 or offset < 0:
        raise ValueError('分页参数无效')

    needle = query.strip().casefold()
    matches = []
    for record in records:
        counts['all'] += 1
        group = STATUS_GROUPS.get(record['status'])
        if group:
            counts[group] += 1
        if status != 'all' and status != group:
            continue
        if kind != 'all':
            engine = record.get('options', {}).get('engine')
            category = {'interpolate': 'interpolate', 'export': 'frames'}.get(engine, 'enhance')
            if kind != category:
                continue
        if needle and needle not in record.get('name', '').casefold():
            continue
        matches.append(record)

    matches.sort(key=lambda record: (record['created'], record['id']), reverse=True)
    return matches[offset:offset + limit], len(matches), counts
