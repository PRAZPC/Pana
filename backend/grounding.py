"""Bind requests to complete source labels."""


def best_labels(question, groups):
    """Prefer a complete name over shared words. Preserve competing full names."""
    from .reader import keys

    query = keys(question)
    complete = {}
    partial = []
    for identity, labels in groups.items():
        for label in labels:
            words = keys(label)
            if not words or not words & query:
                continue
            if words <= query:
                complete.setdefault(identity, []).append(words)
            elif identity not in partial:
                partial.append(identity)
    if not complete:
        return partial
    return [
        i
        for i, matches in complete.items()
        if any(
            not any(name < other for group in complete.values() for other in group)
            for name in matches
        )
    ]
