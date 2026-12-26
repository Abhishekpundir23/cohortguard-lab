"""Deterministic source-dependent data for honest report-workload measurements.

This is synthetic benchmark input, not a security identifier or a simulation of
private-data delivery. A trusted harness and a worker can independently generate
the same bytes from an already-authorized fixture specification. The generator
has intentionally simple arithmetic and can map different source names to the
same data; it supplies no uniqueness or cryptographic property.

Positive sizes allocate and fill exactly ``state_kib * 1024`` retained payload
bytes. Zero selects a 64-byte control fixture, not a zero-memory worker. These
counts exclude Python object headers, allocator effects, and report temporaries.
The generator writes all payload bytes; it does not use lazy zero-filled pages.
"""

from dataclasses import dataclass


MAX_STATE_KIB = 8192
CONTROL_BYTES = 64
_BUCKET_TABLE = bytes(value // 32 for value in range(256))


def _source_bytes(source):
    if not isinstance(source, str) or not 1 <= len(source) <= 255:
        raise ValueError("source must be a string of 1..255 characters")
    if source.strip() != source or not source.isprintable():
        raise ValueError("source must be unpadded printable text")
    try:
        return source.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("source must be valid UTF-8 text") from error


def _payload_size(state_kib):
    if type(state_kib) is not int or not 0 <= state_kib <= MAX_STATE_KIB:
        raise ValueError("state_kib must be an integer in 0..8192")
    return state_kib * 1024 if state_kib else CONTROL_BYTES


@dataclass(frozen=True)
class ReportFixture:
    """Immutable retained data plus its trusted synthetic fixture specification."""

    source: str
    state_kib: int
    data: bytes

    def __post_init__(self):
        _source_bytes(self.source)
        expected = _payload_size(self.state_kib)
        if type(self.data) is not bytes or len(self.data) != expected:
            raise ValueError("data must be immutable bytes matching the effective fixture size")

    @property
    def byte_count(self):
        return len(self.data)


def make_fixture(source, state_kib=0):
    """Allocate and touch reproducible data; measure this separately from reuse.

    A source-dependent base is added to a public permutation of 0..63. Values
    are in 1..191, so every page contains nonzero source-dependent bytes. Sources
    A, B and C yield different sums/minima/maxima at every supported size.
    ``bytes`` repetition copies the pattern across the whole backing payload.
    """
    encoded = _source_bytes(source)
    size = _payload_size(state_kib)
    base = 1 + sum((index + 1) * value for index, value in enumerate(encoded)) % 128
    pattern = bytes(base + (index * 17) % 64 for index in range(64))
    # Both the control and all positive KiB sizes are divisible by 64, avoiding
    # an extra payload-sized slicing copy during construction.
    data = pattern * (size // len(pattern))
    return ReportFixture(source, state_kib, data)


def compute_report(fixture, work=1):
    """Aggregate the full retained data on every pass, returning a small report.

    ``sum``, ``min``, ``max`` and the eight equal-width value buckets describe one
    pass. ``work_total`` and ``logical_bytes_processed`` describe the repeated-
    pass work. The latter is not physical memory traffic: each logical pass
    performs several internal scans to obtain the different aggregates.
    Repeating passes is an explicit workload-cost multiplier, not additional
    logical records or an independently validated production query workload.

    Bucket translation uses one temporary buffer the size of the input, freed
    at the end of each pass. Peak RSS therefore exceeds retained payload bytes;
    a benchmark must measure it rather than equating the two.
    """
    if not isinstance(fixture, ReportFixture):
        raise TypeError("fixture must be a ReportFixture")
    if type(work) is not int or not 1 <= work <= 100:
        raise ValueError("work must be an integer in 1..100")
    work_total = 0
    for _ in range(work):
        total = sum(fixture.data)
        minimum = min(fixture.data)
        maximum = max(fixture.data)
        buckets = fixture.data.translate(_BUCKET_TABLE)
        histogram = [buckets.count(bucket) for bucket in range(8)]
        del buckets
        work_total += total
    return {
        "source": fixture.source,
        "requested_state_kib": fixture.state_kib,
        "byte_count": fixture.byte_count,
        "passes": work,
        "sum": total,
        "min": minimum,
        "max": maximum,
        "histogram": histogram,
        "work_total": work_total,
        "logical_bytes_processed": fixture.byte_count * work,
    }
