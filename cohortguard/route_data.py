"""Two exact representations of a synthetic customer sales snapshot.

Preflight runs at trusted ingestion, before requests. It checks equivalence,
never permission. A caller must still authorize the specific input it uses.
"""

from dataclasses import dataclass, field


_PART = 64 * 1024
_SNAPSHOT = "s1"


@dataclass(frozen=True, slots=True)
class Partition:
    target: str
    snapshot: str
    start: int
    stop: int
    count: int
    total: int


@dataclass(frozen=True, slots=True)
class Source:
    target: str
    snapshot: str
    detail: bytes = field(repr=False)
    partitions: tuple[Partition, ...] = field(repr=False)


def _size(target, mib):
    if type(target) is not str or len(target) != 1 or target not in "ABCDEF":
        raise ValueError("unknown customer")
    if type(mib) is not int or mib not in (1, 4, 6, 8):
        raise ValueError("unsupported snapshot size")
    return mib * 1024 * 1024


def _pattern(target):
    return bytes((j * 17 + ord(target) - 64) % 251 + 1 for j in range(256))


def make_source(target, mib):
    """Materialize one row per byte (amount in cents) and a separate rollup."""
    size = _size(target, mib)
    detail = _pattern(target) * (size // 256)
    partitions = tuple(
        Partition(target, _SNAPSHOT, i, i + _PART, _PART, sum(detail[i:i + _PART]))
        for i in range(0, size, _PART)
    )
    return Source(target, _SNAPSHOT, detail, partitions)


def _matches(item, target):
    return (type(item.target) is str and item.target == target
            and type(item.snapshot) is str and item.snapshot == _SNAPSHOT)


def certify(source, target, mib):
    """Validate immutable inputs against a trusted fixture specification.

    Each half-open interval must occur exactly once in canonical order.
    Checking only grand totals could miss overlapping or compensating errors.
    """
    size = _size(target, mib)
    if type(source) is not Source or not _matches(source, target):
        raise ValueError("wrong source or snapshot")
    if type(source.detail) is not bytes or len(source.detail) != size:
        raise ValueError("wrong detail representation")
    if type(source.partitions) is not tuple or len(source.partitions) != size // _PART:
        raise ValueError("wrong partition coverage")

    expected = _pattern(target) * (_PART // 256)
    for i, part in enumerate(source.partitions):
        if type(part) is not Partition or not _matches(part, target):
            raise ValueError("wrong partition origin")
        if any(type(n) is not int for n in (part.start, part.stop, part.count, part.total)):
            raise ValueError("invalid partition values")
        start = i * _PART
        if (part.start, part.stop, part.count) != (start, start + _PART, _PART):
            raise ValueError("invalid partition interval or count")
        chunk = source.detail[start:start + _PART]
        if chunk != expected or part.total != sum(chunk):
            raise ValueError("detail or partition sum disagrees with the snapshot")


def compute(source, route):
    """Read only the chosen representation of a previously certified source."""
    if route == "D":
        return len(source.detail), sum(source.detail)
    if route == "V":
        return sum(p.count for p in source.partitions), sum(p.total for p in source.partitions)
    raise ValueError("unknown representation")
