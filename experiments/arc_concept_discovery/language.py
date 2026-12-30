"""Typed measurement grammar and execution. No task IDs, labels or target macros."""
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations, product
from operator import add, mul, sub

BACKGROUND = ("top1", "top2", "zero")
DIRECTION = ("max", "min")
FIELDS = ("color", "column", "row")
REDUCE = {"count": len, "sum": sum, "min": min, "max": max}
BINARY = {"+": add, "-": sub, "*": mul}


def frozen(grid):
    return tuple(tuple(row) for row in grid)


@dataclass(frozen=True)
class Term:
    left: str
    op: str = ""
    right: str = ""

    @property
    def name(self):
        return self.left + self.op + self.right

    @property
    def nodes(self):
        return 5 if self.op else 2  # each leaf is a grouping and a reduction

    def run(self, values):
        a = values[self.left]
        return BINARY[self.op](a, values[self.right]) if self.op else a


# All three fields partition exactly the same pixels. Retain one sum.
ATOMS = tuple(sorted(f"{fn}({field})" for field in FIELDS for fn in REDUCE
                     if fn != "sum" or field == FIELDS[0]))
UNARY = tuple(Term(a) for a in ATOMS)
COMPOSITES = tuple(sorted((Term(a, op, b) for a, b in combinations(ATOMS, 2)
                           for op in BINARY), key=lambda t: t.name))


@dataclass(frozen=True)
class Rule:
    term: Term
    bg: str
    direction: str

    @property
    def name(self):
        return f"{self.bg}/{self.direction}/{self.term.name}"


def expand(terms):
    return tuple(Rule(*fields) for fields in product(terms, BACKGROUND, DIRECTION))


BASE = expand(UNARY)
SPACE = BASE + expand(COMPOSITES)
INDEX = {p.name: i for i, p in enumerate(SPACE)}


def components(grid, bg):
    """All non-background cells, including zero when the background is nonzero."""
    h, w = len(grid), len(grid[0])
    seen = set()
    for r in range(h):
        for c in range(w):
            if grid[r][c] == bg or (r, c) in seen:
                continue
            todo = [(r, c)]
            seen.add((r, c))
            cells = []
            while todo:
                i, j = todo.pop()
                cells.append((i, j))
                for u, v in ((i-1, j), (i+1, j), (i, j-1), (i, j+1)):
                    if (0 <= u < h and 0 <= v < w and grid[u][v] != bg
                            and (u, v) not in seen):
                        seen.add((u, v))
                        todo.append((u, v))
            yield cells


class Region:
    def __init__(self, grid, cells):
        rows, cols = zip(*cells)
        self.fields = {"row": Counter(rows), "column": Counter(cols),
                       "color": Counter(grid[i][j] for i, j in cells)}
        left, right = min(cols), max(cols)
        self.crop = tuple(row[left:right+1] for row in grid[min(rows):max(rows)+1])

    @cached_property
    def values(self):
        result = {}
        for field, hist in self.fields.items():
            counts = tuple(hist.values())
            for name, reduce in REDUCE.items():
                if name == "sum" and field != FIELDS[0]:
                    continue
                result[f"{name}({field})"] = reduce(counts)
        return result


class View:
    def __init__(self, grid, bg):
        self.regions = tuple(Region(grid, cells) for cells in components(grid, bg))
        self._cache = {}

    def apply(self, rule):
        """Tied extrema abstain even if two boxes contain the same image."""
        if not self.regions:
            return None
        if len(self.regions) == 1:
            return self.regions[0].crop
        if rule.term not in self._cache:
            self._cache[rule.term] = [rule.term.run(x.values) for x in self.regions]
        scores = self._cache[rule.term]
        best = (max if rule.direction == "max" else min)(scores)
        if scores.count(best) != 1:
            return None
        return self.regions[scores.index(best)].crop


class Image:
    def __init__(self, grid):
        self.grid = frozen(grid)
        counts = Counter(c for row in self.grid for c in row)
        ordered = sorted(counts, key=lambda c: (-counts[c], c))
        self.colors = dict(top1=ordered[0], top2=ordered[min(1, len(ordered)-1)], zero=0)
        self.views = {}

    def view(self, mode):
        color = self.colors[mode]
        if color not in self.views:
            self.views[color] = View(self.grid, color)
        return self.views[color]


class Demonstrations:
    def __init__(self, pairs):
        if not pairs:
            raise ValueError("a task needs at least one demonstration")
        self.items = [(Image(p["input"]), frozen(p["output"])) for p in pairs]

    def fits(self, rule):
        return all(image.view(rule.bg).apply(rule) == target for image, target in self.items)

    def discriminative(self, mode):
        return sum(len(image.view(mode).regions) >= 2 for image, _ in self.items) >= 2
