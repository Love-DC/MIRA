"""Bounded four-neighbor topology for the data-only authored field editor."""
from collections import deque


def connected_field(rows):
    """Return (cells reachable from A, B's location) for validated editor rows."""
    height, width = len(rows), len(rows[0])
    positions = {
        mark: (x, y)
        for y, row in enumerate(rows)
        for x, mark in enumerate(row)
        if mark in ("A", "B")
    }
    start = positions["A"]
    reachable = {start}
    frontier = deque([start])
    while frontier:
        x, y = frontier.popleft()
        for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            nx, ny = cell
            if 0 <= nx < width and 0 <= ny < height and rows[ny][nx] != "#" and cell not in reachable:
                frontier.append(cell)
                reachable.add(cell)
    return reachable, positions["B"]
