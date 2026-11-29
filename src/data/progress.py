"""Report throttled progress for stages with known record totals."""

from time import monotonic


class RecordProgress:
    def __init__(self, label, total, emit):
        self.label = label
        self.total = total
        self.emit = emit
        self.start = monotonic()
        self.last = self.start

    def update(self, count, *, final=False):
        if self.emit is None or (not final and count % 4096):
            return
        now = monotonic()
        if not final and now - self.last < 2:
            return
        self.last = now
        elapsed = now - self.start
        measured = f"{count:,} records"
        if self.total and count <= self.total:
            eta = elapsed * (self.total - count) / count if count else 0
            measured = f"{count / self.total:.1%} ({count:,}/{self.total:,} records), ETA {eta:.0f}s"
        self.emit(f"{self.label}: {measured}, elapsed {elapsed:.1f}s")
