"""Search support for normalized transcripts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from .storage import RunRecord, Storage
from .util import open_text_maybe_gzip


@dataclass(slots=True)
class SearchResult:
    run: RunRecord
    source: Path
    line_number: int
    text: str

    @property
    def label(self) -> str:
        metadata = self.run.metadata
        pane = metadata.get("pane", {})
        window = metadata.get("window", {})
        session = metadata.get("session", {})
        return (
            f"{session.get('name', '?')}:{window.get('index', '?')}."
            f"{pane.get('index', '?')} {pane.get('id', '?')} "
            f"{metadata.get('started_at', metadata.get('created_at', '?'))}"
        )


def search_runs(
    storage: Storage,
    runs: Iterable[RunRecord],
    query: str,
    *,
    regex: bool = False,
    ignore_case: bool = True,
    limit: int = 5000,
) -> Iterator[SearchResult]:
    if not query:
        return
    try:
        pattern = re.compile(query, re.IGNORECASE if ignore_case else 0) if regex else None
    except re.error as exc:
        raise ValueError(f"invalid regular expression: {exc}") from exc
    needle = query.casefold() if ignore_case and not regex else query
    emitted = 0
    for run in runs:
        for source in storage.transcript_files(run.path, "clean"):
            try:
                with open_text_maybe_gzip(source) as handle:
                    for line_number, line in enumerate(handle, start=1):
                        text = line.rstrip("\n")
                        matched = (
                            bool(pattern.search(text))
                            if pattern
                            else needle in (text.casefold() if ignore_case else text)
                        )
                        if not matched:
                            continue
                        yield SearchResult(run, source, line_number, text)
                        emitted += 1
                        if emitted >= limit:
                            return
            except OSError:
                continue
