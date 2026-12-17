"""Fastest maze shortest-path solver.

Portfolio per maze:
  1. Monotone DFS (moves only towards E).  Any path it finds has length
     equal to the Manhattan distance, so it is optimal.  This settles
     open / sparse / lattice mazes while touching only a sliver of cells.
     Capped, so a failing probe cannot waste much time.
  2. Bitset BFS from E over the whole grid packed into one Python int
     (one bit per cell, one spare wall bit per row).  Each level is a
     handful of C-speed big-int shifts/ands.  Ideal when the frontier
     is wide; if the frontier is still tiny after some levels the maze
     is corridor-like and we bail out to:
  3. Bidirectional cell BFS on a padded byte grid, expanding the
     smaller frontier.  Ideal for perfect / serpentine / dense mazes
     and for a tiny enclosed component on either side.
"""
from os import listdir

# bytes.translate table: open cells -> '1', everything else -> '0'
_T = bytearray(b"0" * 256)
_T[46] = 49  # .
_T[83] = 49  # S
_T[69] = 49  # E
_TABLE = bytes(_T)

# grid encoding: open 0, visited-from-S 1, visited-from-E 2, wall 3
_G = bytearray(b"\x03" * 256)
_G[46] = 0   # .
_G[83] = 1   # S
_G[69] = 2   # E
_GTABLE = bytes(_G)


def _grid(maze, width):
    """Padded byte grid: wall border rows, newlines become walls, so
    neighbour indices x-1, x+1, x-width, x+width never wrap."""
    return bytearray(b"\x03" * width + maze.translate(_GTABLE) + b"\x03" * width)


def _mono(maze, width, start, goal, dist, cap):
    """DFS using only moves that reduce the Manhattan distance.
    Returns dist on success, None on failure / cap exceeded.
    start/goal are indices into maze (stride == width)."""
    sr, sc = divmod(start, width)
    er, ec = divmod(goal, width)
    steps = []
    if ec != sc:
        steps.append(1 if ec > sc else -1)
    if er != sr:
        steps.append(width if er > sr else -width)
    grid = _grid(maze, width)
    # shift into padded grid coordinates
    s = start + width
    e = goal + width
    if len(steps) == 1:
        step = steps[0]
        x = s
        for _ in range(dist):
            x += step
            if x == e:
                return dist
            if grid[x]:
                return None
        return None
    step0, step1 = steps
    stack = []
    push = stack.append
    pop = stack.pop
    x = s
    seen = 1
    while True:
        y0 = x + step0
        y1 = x + step1
        v0 = grid[y0]
        v1 = grid[y1]
        if v0 == 2 or v1 == 2:
            return dist
        if not v0:
            if not v1:
                grid[y1] = 3
                push(y1)
                seen += 1
            grid[y0] = 3
            x = y0
            seen += 1
        elif not v1:
            grid[y1] = 3
            x = y1
            seen += 1
        elif stack:
            x = pop()
        else:
            return None
        if seen > cap:
            return None


def _cell_bi(maze, width):
    """Bidirectional BFS, expanding the smaller frontier each level."""
    grid = _grid(maze, width)
    s = grid.find(1)
    e = grid.find(2)
    fa = [s]
    fb = [e]
    da = 0
    db = 0
    g = grid
    w = width
    while fa and fb:
        if len(fa) <= len(fb):
            da += 1
            nf = []
            ap = nf.append
            for x in fa:
                y = x - 1
                v = g[y]
                if not v:
                    g[y] = 1
                    ap(y)
                elif v == 2:
                    return da + db
                y = x + 1
                v = g[y]
                if not v:
                    g[y] = 1
                    ap(y)
                elif v == 2:
                    return da + db
                y = x - w
                v = g[y]
                if not v:
                    g[y] = 1
                    ap(y)
                elif v == 2:
                    return da + db
                y = x + w
                v = g[y]
                if not v:
                    g[y] = 1
                    ap(y)
                elif v == 2:
                    return da + db
            fa = nf
        else:
            db += 1
            nf = []
            ap = nf.append
            for x in fb:
                y = x - 1
                v = g[y]
                if not v:
                    g[y] = 2
                    ap(y)
                elif v == 1:
                    return da + db
                y = x + 1
                v = g[y]
                if not v:
                    g[y] = 2
                    ap(y)
                elif v == 1:
                    return da + db
                y = x - w
                v = g[y]
                if not v:
                    g[y] = 2
                    ap(y)
                elif v == 1:
                    return da + db
                y = x + w
                v = g[y]
                if not v:
                    g[y] = 2
                    ap(y)
                elif v == 1:
                    return da + db
            fb = nf
    return -1


def _bitset_from_e(maze, width, start, goal, dist):
    """Bitset BFS from E.  Returns the distance, -1, or None to bail
    out to the cell search when the frontier stays corridor-thin."""
    n = len(maze)
    unvisited = int(maze.translate(_TABLE), 2)
    frontier = 1 << (n - 1 - goal)
    target = 1 << (n - 1 - start)
    unvisited ^= frontier
    d = 0
    w = width
    while frontier:
        d += 1
        frontier = (
            (frontier << 1) | (frontier >> 1) | (frontier << w) | (frontier >> w)
        ) & unvisited
        if d >= dist and not (d - dist) & 1 and frontier & target:
            return d
        unvisited ^= frontier
        if d == 24:
            if frontier.bit_count() <= 3:
                return None
        elif d == 64:
            if frontier.bit_count() <= 16:
                return None
    return -1


def solve(maze):
    nl = maze.find(b"\n")
    cols = nl if nl >= 0 else len(maze)
    width = cols + 1
    start = maze.find(83)
    goal = maze.find(69)
    sr, sc = divmod(start, width)
    er, ec = divmod(goal, width)
    dist = abs(er - sr) + abs(ec - sc)
    if dist == 1:
        return 1
    n = len(maze)
    cap = 22 * dist
    if cap < 6000:
        cap = 6000
    third = n // 3
    if cap > third:
        cap = third if third > 6000 else 6000
    ans = _mono(maze, width, start, goal, dist, cap)
    if ans is not None:
        return ans
    if n < 30000:
        return _cell_bi(maze, width)
    ans = _bitset_from_e(maze, width, start, goal, dist)
    if ans is not None:
        return ans
    return _cell_bi(maze, width)


def main():
    name = listdir("/input")[0]
    with open("/input/" + name, "rb") as fh:
        data = fh.read()
    answers = []
    for maze in data.split(b"\n\n"):
        if len(maze) > 1:
            answers.append(str(solve(maze)))
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    with open("/output/" + out_name, "w") as fh:
        fh.write("\n".join(answers) + "\n")


main()
