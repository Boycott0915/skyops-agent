"""Domain model: explicit state machines, identifiers and invariants.

This layer has no I/O and no framework dependency. It is the single source of
truth for which transitions are legal; LangGraph and the API must consult it
rather than duplicating state rules.
"""
