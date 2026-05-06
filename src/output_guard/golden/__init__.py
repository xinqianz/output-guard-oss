"""Golden layer · regression harness over Guard.

Public surface (see also :mod:`output_guard.__init__`):

    from output_guard import GoldenSet, GoldenEntry, VerifyReport, DiffEntry

Unlike Rule / Judge, the Golden layer does *not* implement the
:class:`~output_guard.core.engine.EvaluationLayer` protocol. It operates
**above** a :class:`~output_guard.core.engine.Guard` instance and ensures
that verdict decisions remain stable as ``output-guard.yaml`` or the underlying
layer code evolves.
"""
from output_guard.golden.record import GoldenSet
from output_guard.golden.schema import (
    DiffEntry,
    EntrySnapshot,
    GoldenEntry,
    LayerSnapshot,
    VerifyReport,
)

__all__ = [
    "DiffEntry",
    "EntrySnapshot",
    "GoldenEntry",
    "GoldenSet",
    "LayerSnapshot",
    "VerifyReport",
]
