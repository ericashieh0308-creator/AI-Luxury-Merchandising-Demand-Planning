"""Aggregate operational findings while retaining source row pointers locally."""

from collections import Counter


class Quality:
    def __init__(self, connection):
        self.connection = connection
        self.counts = Counter()
        self.missing = Counter()

    def at(self, file_id: int, line: int):
        def add(code: str, severity: str, rejected: bool = False):
            self.counts[severity, code] += 1
            self.connection.execute(
                "INSERT INTO ingestion_exception VALUES (?, ?, ?, ?, ?)",
                (file_id, line, code, severity, int(rejected)),
            )
        return add

    def summarize(self, code: str, severity: str, count: int = 1):
        if count:
            self.counts[severity, code] += count

    def report(self):
        return [{"severity": severity, "code": code, "count": count}
                for (severity, code), count in sorted(self.counts.items())]
