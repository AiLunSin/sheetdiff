"""Column matching and row alignment.

Two problems have to be solved before a cell-by-cell diff makes sense:

1. **Which column on the left is which column on the right?** Columns get
   renamed, reordered and inserted between versions. Matching by position
   produces a diff where every cell is red; matching by name alone misses
   renames. We combine normalised names with a value-overlap check.

2. **Which row on the left is which row on the right?** Without a primary key
   we fall back to exact-content matching plus fuzzy pair scoring. With a key,
   alignment is exact and row *movement* stops being reported as a change -
   which is the single biggest usability win over naive `diff`-style tools.

Row alignment without a key used to be a plain O(n*m) comparison with a hard
budget: past 400k candidate pairs it gave up and reported every touched row as
one removal plus one addition. At 100k rows that wall is hit by a build that
edits a few percent of the table, so the most useful case degraded into noise.

The replacement is blocking, in the information-retrieval sense:

* rows that normalise to the same signature are paired outright (O(n));
* the rest are bucketed on a *single column at a time*, most discriminative
  column first, and only pairs that share a value are scored. A bucket that is
  too large to be informative (say 5000 rows sharing ``类型=消耗品``) is skipped
  rather than cross-producted;
* whatever survives gets an exact similarity pass, but only while the
  remaining cross-product stays small.

The common case - an edit to a few percent of rows - is therefore close to
O(n) per column, with no hard cut-off. The fallback is still there for genuinely
unrelated tables: they end up as additions and removals, which is the honest
answer, and never as an out-of-memory kill.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from .normalize import DEFAULT_CELL_OPTS, CellOpts, cell_key, is_blank, normalize_name, similarity
from .types import Sheet

# Cell keys are pure functions of the value, and config tables repeat the same
# handful of values in every row. Memoising turns three million normalisation
# calls into roughly the number of distinct values.
_KEY_CACHE_LIMIT = 200_000

# Residual cross-product that still gets an exact similarity pass, expressed as
# *cost* rather than pair count: the expensive part is the per-cell comparison,
# so 2k pairs over 30 columns and 20k pairs over 3 columns cost the same.
_BRUTE_CELL_BUDGET = 60_000

# Rows whose key tuple is memoised. Bounds the scorer's memory when the two
# tables have nothing in common and every row lands in the fallback.
_ROW_KEY_CACHE_LIMIT = 20_000

# Pairs scored inside one shared value. Above this the value says nothing about
# identity ("消耗品" matching 5000 rows on each side) and scoring it is waste.
_BUCKET_PAIR_CAP = 64

# Hard ceiling on total pair scorings for one sheet, so a pathological table
# degrades to add/remove instead of spinning for minutes.
_SCORED_PAIR_CAP = 200_000

# A column with fewer distinct values than this cannot tell rows apart.
_MIN_BLOCK_DISTINCT = 4


@dataclass
class ColumnMap:
    pairs: list[tuple[int, int]] = field(default_factory=list)
    added: list[int] = field(default_factory=list)
    removed: list[int] = field(default_factory=list)
    renamed: list[tuple[int, int]] = field(default_factory=list)
    reordered: bool = False

    @property
    def old_to_new(self) -> dict[int, int]:
        return {old: new for old, new in self.pairs}

    @property
    def new_to_old(self) -> dict[int, int]:
        return {new: old for old, new in self.pairs}


@dataclass
class RowAlignment:
    pairs: list[tuple[int, int, float]] = field(default_factory=list)
    removed: list[int] = field(default_factory=list)
    added: list[int] = field(default_factory=list)
    # (display key, count in base, count in target)
    duplicate_keys: list[tuple[str, int, int]] = field(default_factory=list)
    # (key display, base row indices, target row indices) for blank-key rows
    blank_keys: list[tuple[list[int], list[int]]] = field(default_factory=list)
    reordered: bool = False


class _KeyCache:
    """Memoised :func:`sheetdiff.normalize.cell_key` for one diff run."""

    __slots__ = ("opts", "cache")

    def __init__(self, opts: CellOpts) -> None:
        self.opts = opts
        self.cache: dict[Any, tuple[str, Any]] = {}

    def key(self, value: Any) -> tuple[str, Any]:
        cache = self.cache
        try:
            cached = cache.get(value)
        except TypeError:  # unhashable value, cannot be memoised
            return cell_key(value, self.opts)
        if cached is not None:
            return cached
        key = cell_key(value, self.opts)
        if len(cache) < _KEY_CACHE_LIMIT:
            cache[value] = key
        return key


def _get(row: Sequence[Any], index: int) -> Any:
    return row[index] if 0 <= index < len(row) else None


def _column_values(
    sheet: Sheet,
    index: int,
    keys: _KeyCache,
    limit: int = 200,
) -> list[str]:
    values: list[str] = []
    for row in sheet.rows:
        value = _get(row, index)
        if not is_blank(value):
            values.append(str(keys.key(value)[1]))
            if len(values) >= limit:
                break
    return values


def _jaccard(left: Sequence[str], right: Sequence[str]) -> float:
    set_left, set_right = set(left), set(right)
    if not set_left and not set_right:
        return 1.0
    if not set_left or not set_right:
        return 0.0
    return len(set_left & set_right) / len(set_left | set_right)


def _dominant_kind(sheet: Sheet, index: int, keys: _KeyCache, sample: int = 200) -> str:
    counts: dict[str, int] = {}
    for row in sheet.rows[:sample]:
        value = _get(row, index)
        if is_blank(value):
            continue
        kind = keys.key(value)[0]
        counts[kind] = counts.get(kind, 0) + 1
    if not counts:
        return "blank"
    return max(counts, key=lambda name: counts[name])


def _multiset_overlap(left: Sequence[str], right: Sequence[str]) -> float:
    """Share of values that can be paired up, counting duplicates.

    ``["a","a","b"]`` vs ``["a","b","b"]`` scores 2/3, not 1.0: the value sets
    are identical but the distributions are not, which is exactly the signal
    that separates a real rename from two unrelated boolean/flag columns.
    """
    counts_left = Counter(left)
    counts_right = Counter(right)
    common = sum(min(count, counts_right[key]) for key, count in counts_left.items() if key in counts_right)
    total = max(sum(counts_left.values()), sum(counts_right.values()))
    return common / total if total else 1.0


def match_columns(base: Sheet, target: Sheet, opts: CellOpts = DEFAULT_CELL_OPTS) -> ColumnMap:
    """Match base columns to target columns."""
    keys = _KeyCache(opts)
    result = ColumnMap()
    names_base = [normalize_name(name) for name in base.columns]
    names_target = [normalize_name(name) for name in target.columns]

    used_base: set = set()
    used_target: set = set()
    exact_pairs: set = set()

    # Pass 1: identical normalised names.
    buckets: dict[str, list[int]] = {}
    for index, name in enumerate(names_target):
        buckets.setdefault(name, []).append(index)
    for index, name in enumerate(names_base):
        for candidate in buckets.get(name, []):
            if candidate not in used_target:
                result.pairs.append((index, candidate))
                exact_pairs.add((index, candidate))
                used_base.add(index)
                used_target.add(candidate)
                break

    # Pass 2: fuzzy rename detection. Target values are sampled once, not once
    # per candidate: the nested Sampling was the quadratic part here.
    target_values: dict[int, list[str]] = {}
    candidates: list[tuple[float, int, int, float, float]] = []
    for index in range(len(names_base)):
        if index in used_base:
            continue
        values_base = _column_values(base, index, keys)
        for candidate in range(len(names_target)):
            if candidate in used_target:
                continue
            name_score = SequenceMatcher(None, names_base[index], names_target[candidate]).ratio()
            values_target = target_values.get(candidate)
            if values_target is None:
                values_target = _column_values(target, candidate, keys)
                target_values[candidate] = values_target
            value_score = _jaccard(values_base, values_target)
            combined = 0.6 * name_score + 0.4 * value_score
            if name_score >= 0.86 or (name_score >= 0.55 and value_score >= 0.75):
                candidates.append((combined, index, candidate, name_score, value_score))

    candidates.sort(reverse=True)
    for _, index, candidate, _, _ in candidates:
        if index in used_base or candidate in used_target:
            continue
        result.pairs.append((index, candidate))
        used_base.add(index)
        used_target.add(candidate)

    # Pass 3: "same data, new header". A dropped column plus an added column
    # whose values overlap almost completely (as a multiset) is a rename, even
    # when the header text shares nothing (售价 -> 价格, Price -> Unit Cost).
    #
    # The multiset overlap - rather than a plain value-set overlap - is what
    # keeps two unrelated boolean columns from pairing up: matching set members
    # is not enough, the occurrence counts have to add up as well. Sampling is
    # wide because coverage has to stay accurate when a handful of values were
    # legitimately edited in between versions.
    leftover_base = [index for index in range(len(names_base)) if index not in used_base]
    leftover_target = [index for index in range(len(names_target)) if index not in used_target]
    if leftover_base and leftover_target:
        base_values = {index: _column_values(base, index, keys, limit=1000) for index in leftover_base}
        target_wide = {index: _column_values(target, index, keys, limit=1000) for index in leftover_target}
        base_kinds = {index: _dominant_kind(base, index, keys) for index in leftover_base}
        target_kinds = {index: _dominant_kind(target, index, keys) for index in leftover_target}
        value_pairs: list[tuple[float, int, int]] = []
        for index in leftover_base:
            values_base = base_values[index]
            if len(values_base) < 2:
                continue
            kind_base = base_kinds[index]
            for candidate in leftover_target:
                if target_kinds[candidate] != kind_base:
                    continue
                values_target = target_wide[candidate]
                if len(values_target) < 2:
                    continue
                overlap = _multiset_overlap(values_base, values_target)
                if overlap >= 0.94:
                    value_pairs.append((overlap, index, candidate))
        value_pairs.sort(reverse=True)
        for _, index, candidate in value_pairs:
            if index in used_base or candidate in used_target:
                continue
            result.pairs.append((index, candidate))
            used_base.add(index)
            used_target.add(candidate)

    result.pairs.sort()
    result.renamed = [(old, new) for old, new in result.pairs if (old, new) not in exact_pairs]
    result.added = [index for index in range(len(target.columns)) if index not in used_target]
    result.removed = [index for index in range(len(base.columns)) if index not in used_base]

    new_order = [new for _, new in result.pairs]
    result.reordered = new_order != sorted(new_order)
    return result


def align_rows(
    base: Sheet,
    target: Sheet,
    column_pairs: Sequence[tuple[int, int]],
    key_pairs: Sequence[tuple[int, int]] = (),
    opts: CellOpts = DEFAULT_CELL_OPTS,
    min_similarity: float = 0.6,
) -> RowAlignment:
    """Pair base rows with target rows."""
    alignment = RowAlignment()
    keys = _KeyCache(opts)
    if key_pairs:
        _align_by_key(base, target, column_pairs, key_pairs, keys, alignment, min_similarity)
    else:
        _match_rows(
            base,
            target,
            range(len(base.rows)),
            range(len(target.rows)),
            column_pairs,
            keys,
            alignment,
            min_similarity,
        )
    _detect_reorder(base, target, alignment)
    return alignment


def _align_by_key(
    base: Sheet,
    target: Sheet,
    column_pairs: Sequence[tuple[int, int]],
    key_pairs: Sequence[tuple[int, int]],
    keys: _KeyCache,
    alignment: RowAlignment,
    min_similarity: float,
) -> None:
    old_key_indices = [old for old, _ in key_pairs]
    new_key_indices = [new for _, new in key_pairs]

    # Queue per key rather than a list that is popped from the front: duplicate
    # keys are common in hand-maintained config tables and pop(0) is O(n) each,
    # which turned a 100k-row table with a bad key column into O(n^2).
    groups: dict[tuple[Any, ...], list[int]] = {}
    heads: dict[tuple[Any, ...], int] = {}
    blank_base: list[int] = []
    for index, row in enumerate(base.rows):
        key = _row_signature(row, old_key_indices, keys)
        if all(part[0] == "blank" for part in key):
            blank_base.append(index)
            continue
        groups.setdefault(key, []).append(index)

    counts_base = {key: len(rows) for key, rows in groups.items()}
    counts_target: dict[tuple[Any, ...], int] = {}
    displays: dict[tuple[Any, ...], str] = {}

    blank_target: list[int] = []
    for index, row in enumerate(target.rows):
        key = _row_signature(row, new_key_indices, keys)
        if all(part[0] == "blank" for part in key):
            blank_target.append(index)
            continue
        counts_target[key] = counts_target.get(key, 0) + 1
        displays.setdefault(key, _display_key(row, new_key_indices))

        bucket = groups.get(key)
        if bucket is None:
            alignment.added.append(index)
            continue
        head = heads.get(key, 0)
        if head < len(bucket):
            alignment.pairs.append((bucket[head], index, 1.0))
            heads[key] = head + 1
        else:
            alignment.added.append(index)

    for key, rows in groups.items():
        head = heads.get(key, 0)
        if head < len(rows):
            alignment.removed.extend(rows[head:])

    for key in set(counts_base) | set(counts_target):
        left = counts_base.get(key, 0)
        right = counts_target.get(key, 0)
        if left > 1 or right > 1:
            alignment.duplicate_keys.append((displays.get(key, str(key)), left, right))

    if blank_base or blank_target:
        alignment.blank_keys.append((blank_base, blank_target))
        _match_rows(base, target, blank_base, blank_target, column_pairs, keys, alignment, min_similarity)


def _display_key(row: Sequence[Any], indices: Sequence[int]) -> str:
    return " / ".join("" if is_blank(_get(row, i)) else str(_get(row, i)) for i in indices)


def _row_signature(row: Sequence[Any], indices: Sequence[int], keys: _KeyCache) -> tuple[Any, ...]:
    return tuple(keys.key(_get(row, index)) for index in indices)


class _RowScorer:
    """Row-to-row similarity with a cheap reject in front of the expensive part.

    The original scoring ran a ``SequenceMatcher`` per differing cell, which is
    ~250us for a 30-column row pair - fine for a handful of candidates, fatal
    for a cross-product. Two things make it affordable:

    * key tuples are memoised per row, so the "are these cells equal" question
      is a tuple comparison instead of a normalisation;
    * if even crediting every differing cell with the maximum possible 1.0
      cannot reach ``min_similarity``, the pair is rejected without running a
      single string comparison. The returned value is then a bound below the
      threshold, never a plausible score.
    """

    __slots__ = (
        "base",
        "target",
        "pairs",
        "keys",
        "old_indices",
        "new_indices",
        "_base_keys",
        "_target_keys",
    )

    def __init__(
        self,
        base: Sheet,
        target: Sheet,
        column_pairs: Sequence[tuple[int, int]],
        keys: _KeyCache,
    ) -> None:
        self.base = base
        self.target = target
        self.pairs = column_pairs
        self.keys = keys
        self.old_indices = [old for old, _ in column_pairs]
        self.new_indices = [new for _, new in column_pairs]
        self._base_keys: dict[int, tuple[Any, ...]] = {}
        self._target_keys: dict[int, tuple[Any, ...]] = {}

    def _keys_of(
        self, sheet: Sheet, cache: dict[int, tuple[Any, ...]], row_index: int, indices: Sequence[int]
    ) -> tuple[Any, ...]:
        cached = cache.get(row_index)
        if cached is not None:
            return cached
        keys = _row_signature(sheet.rows[row_index], indices, self.keys)
        if len(cache) < _ROW_KEY_CACHE_LIMIT:
            cache[row_index] = keys
        return keys

    def score(self, old_row: int, new_row: int, min_similarity: float) -> float:
        if not self.pairs:
            return 0.0
        left_keys = self._keys_of(self.base, self._base_keys, old_row, self.old_indices)
        right_keys = self._keys_of(self.target, self._target_keys, new_row, self.new_indices)
        total = len(self.pairs)
        equal = 0
        differing: list[tuple[int, int]] = []
        for position, (left, right) in enumerate(zip(left_keys, right_keys, strict=False)):
            if left == right:
                equal += 1
            else:
                differing.append(self.pairs[position])

        upper = (equal + 0.5 * len(differing)) / total
        if upper < min_similarity:
            return upper

        base_row = self.base.rows[old_row]
        target_row = self.target.rows[new_row]
        opts = self.keys.opts
        score = float(equal)
        for old_index, new_index in differing:
            score += 0.5 * similarity(_get(base_row, old_index), _get(target_row, new_index), opts)
        return score / total


def _match_rows(
    base: Sheet,
    target: Sheet,
    base_indices: Iterable[int],
    target_indices: Iterable[int],
    column_pairs: Sequence[tuple[int, int]],
    keys: _KeyCache,
    alignment: RowAlignment,
    min_similarity: float,
) -> None:
    """Pair the given rows: exact signature, then blocked, then brute force."""
    old_indices = [old for old, _ in column_pairs]
    new_indices = [new for _, new in column_pairs]

    # Step 1 - identical content. This is what makes a build that touched a few
    # thousand rows cheap: everything else pairs up in one pass.
    pool: dict[tuple[Any, ...], list[Any]] = {}
    for index in base_indices:
        signature = _row_signature(base.rows[index], old_indices, keys)
        entry = pool.get(signature)
        if entry is None:
            pool[signature] = [[index], 0]
        else:
            entry[0].append(index)

    leftover_target: list[int] = []
    for index in target_indices:
        entry = pool.get(_row_signature(target.rows[index], new_indices, keys))
        if entry is None:
            leftover_target.append(index)
            continue
        rows, head = entry
        if head < len(rows):
            alignment.pairs.append((rows[head], index, 1.0))
            entry[1] = head + 1
        else:
            leftover_target.append(index)

    leftover_base: list[int] = [row for rows, head in pool.values() for row in rows[head:]]
    if not leftover_base or not leftover_target:
        alignment.removed.extend(leftover_base)
        alignment.added.extend(leftover_target)
        return

    scorer = _RowScorer(base, target, column_pairs, keys)
    remaining_base, remaining_target = _blocked_match(
        leftover_base,
        leftover_target,
        scorer,
        keys,
        alignment,
        min_similarity,
    )
    _brute_force(remaining_base, remaining_target, scorer, alignment, min_similarity)

    alignment.removed.sort()
    alignment.added.sort()


def _blocked_match(
    base_indices: Sequence[int],
    target_indices: Sequence[int],
    scorer: _RowScorer,
    keys: _KeyCache,
    alignment: RowAlignment,
    min_similarity: float,
) -> tuple[list[int], list[int]]:
    """Pair rows that share a value in at least one discriminative column.

    Columns are tried from most to least distinct. A column whose values are
    nearly unique is a de-facto primary key, so rows pair on the first pass; a
    column with a handful of values produces buckets too large to be
    informative and is skipped by ``_BUCKET_PAIR_CAP``.
    """
    base, target = scorer.base, scorer.target
    remaining_base: set[int] = set(base_indices)
    remaining_target: set[int] = set(target_indices)
    scored = 0

    stats: list[tuple[int, int, int]] = []
    for old_index, new_index in scorer.pairs:
        distinct_count = len({keys.key(_get(base.rows[index], old_index)) for index in remaining_base})
        stats.append((distinct_count, old_index, new_index))
    stats.sort(key=lambda item: (-item[0], item[1]))

    for distinct, old_index, new_index in stats:
        if distinct < _MIN_BLOCK_DISTINCT:
            break  # columns are sorted, the rest are even less useful
        if not remaining_base or not remaining_target:
            break

        base_buckets: dict[Any, list[int]] = {}
        for index in sorted(remaining_base):
            base_buckets.setdefault(keys.key(_get(base.rows[index], old_index)), []).append(index)
        target_buckets: dict[Any, list[int]] = {}
        for index in sorted(remaining_target):
            target_buckets.setdefault(keys.key(_get(target.rows[index], new_index)), []).append(index)

        for value, base_rows in base_buckets.items():
            target_rows = target_buckets.get(value)
            if not target_rows:
                continue
            if len(base_rows) * len(target_rows) > _BUCKET_PAIR_CAP:
                continue
            best: list[tuple[float, int, int]] = []
            for old_row in base_rows:
                for new_row in target_rows:
                    if old_row not in remaining_base or new_row not in remaining_target:
                        continue
                    score = scorer.score(old_row, new_row, min_similarity)
                    scored += 1
                    if score >= min_similarity:
                        best.append((score, old_row, new_row))
            best.sort(reverse=True)
            for score, old_row, new_row in best:
                if old_row not in remaining_base or new_row not in remaining_target:
                    continue
                alignment.pairs.append((old_row, new_row, score))
                remaining_base.discard(old_row)
                remaining_target.discard(new_row)

        if scored > _SCORED_PAIR_CAP:
            break

    return sorted(remaining_base), sorted(remaining_target)


def _brute_force(
    base_indices: Sequence[int],
    target_indices: Sequence[int],
    scorer: _RowScorer,
    alignment: RowAlignment,
    min_similarity: float,
) -> None:
    """Score the leftovers exactly, while that is still affordable.

    Two 100k-row tables with nothing in common produce a 10^10 cross-product;
    the cell budget turns that into a quick, honest "these rows were added and
    those were removed" instead of a hang.
    """
    remaining_base = list(base_indices)
    remaining_target = list(target_indices)
    cells = len(remaining_base) * len(remaining_target) * len(scorer.pairs)
    if remaining_base and remaining_target and scorer.pairs and cells <= _BRUTE_CELL_BUDGET:
        scored: list[tuple[float, int, int]] = []
        for old_index in remaining_base:
            for new_index in remaining_target:
                score = scorer.score(old_index, new_index, min_similarity)
                if score >= min_similarity:
                    scored.append((score, old_index, new_index))
        scored.sort(reverse=True)
        free_base = set(remaining_base)
        free_target = set(remaining_target)
        for score, old_index, new_index in scored:
            if old_index not in free_base or new_index not in free_target:
                continue
            alignment.pairs.append((old_index, new_index, score))
            free_base.discard(old_index)
            free_target.discard(new_index)
        remaining_base = sorted(free_base)
        remaining_target = sorted(free_target)

    alignment.removed.extend(remaining_base)
    alignment.added.extend(remaining_target)


def _detect_reorder(base: Sheet, target: Sheet, alignment: RowAlignment) -> None:
    if alignment.added or alignment.removed:
        return
    if len(alignment.pairs) != len(base.rows) or len(alignment.pairs) != len(target.rows):
        return
    ordered = sorted(alignment.pairs, key=lambda pair: pair[1])
    old_sequence = [old for old, _, _ in ordered]
    alignment.reordered = old_sequence != sorted(old_sequence)
