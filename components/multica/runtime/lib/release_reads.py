"""同一轮只读取件。只共享调用方明确交接的原件，复读始终直达 CLI。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext


def parallel(function, inputs, *, limit=4):
    with ThreadPoolExecutor(max_workers=limit) as workers:
        return list(workers.map(function, inputs))


def stage(client, label, total=None):
    progress = getattr(client, 'progress', None)
    return progress.stage(label, total) if progress else nullcontext()


def batch(client, label, items, read):
    with stage(client, label, len(items)) as bar:
        def fetch(item):
            result = read(item)
            if bar:
                bar.advance()
            return result
        return parallel(fetch, items, limit=8)


def first_reads(client, results, fallback=None):
    """每个查询只复用一次。仅供单张卡或单个项目使用，不缓存后续读回。"""
    def read(*args):
        if args in results:
            if getattr(client, 'progress', None):
                client.progress.count('reused')
            return results.pop(args)
        return (fallback or client)(*args)
    return read
