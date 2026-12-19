"""Offline scoring for the indexing trial; times are original video milliseconds."""

from statistics import median


def smart_gate(*, time_saved: bool | None, usage_saved: bool | None,
               more_useful: bool | None, critical_misses: int, unsupported_delta: int) -> str:
    goals = (time_saved, usage_saved, more_useful)
    if critical_misses or unsupported_delta > 0 or False in goals:
        return 'hold'
    return 'unknown' if None in goals else 'eligible'


def normalize(title: str) -> str:
    return ' '.join(title.casefold().split())


def chapters(expected: list[tuple[int, str]], found: list[tuple[int, str | None]]) -> dict:
    # Ordered prefix matching. Prefer more matches, then smaller total error.
    # Keep errors and title comparisons for the winning alignment only.
    predictions = sorted(found, key=lambda item: item[0])
    previous = [(0, 0, ())] * (len(predictions) + 1)
    for start, title in sorted(expected):
        row = [previous[0]]
        for j, (time, text) in enumerate(predictions, 1):
            candidates = [previous[j], row[-1]]
            error = abs(start - time)
            if error <= 2000:
                count, cost, pairs = previous[j - 1]
                same = None if text is None else bool(text.strip()) and normalize(title) == normalize(text)
                candidates.append((count + 1, cost - error, pairs + ((error, same),)))
            row.append(max(candidates, key=lambda item: item[:2]))
        previous = row

    count, _, pairs = previous[-1]
    titles = [same for _, same in pairs if same is not None]
    return {
        'matches': count,
        'precision': count / len(found) if found else None,
        'recall': count / len(expected) if expected else None,
        'medianErrorMs': median(error for error, _ in pairs) if count else None,
        'usableTitleRate': sum(titles) / count if count and len(titles) == count else None,
    }
