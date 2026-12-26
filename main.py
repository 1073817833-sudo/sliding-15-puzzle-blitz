"""Exact 15-puzzle solver: lazy A* over additive pattern databases.

Method
------
Four disjoint additive pattern-database partitions guide the search.
Each partition splits the fifteen tiles into four groups; a group's
table, precomputed by 0-1 BFS over the abstract space of its tiles
plus the blank, gives the fewest moves of that group's own tiles
needed to bring them home.  Summing the four groups of a partition
never overestimates the true distance, because every slide moves
exactly one tile and each group counts only its own tiles' slides.

The primary partition (2x2 blocks) is maintained incrementally for
every generated node.  The other three partitions (rows, columns,
shifted blocks) are evaluated lazily, only when a node reaches the
front of the A* heap: if their bound raises the node's f-value, the
node is reinserted with the higher f instead of being expanded.
The goal is accepted only after this lazy evaluation, so the first
goal removed from the heap has the proven minimum move count.

Tables are stored in tables.txt as base64 text of one LZMA stream
holding sixteen tables (four partitions x four groups), each table
indexed by the base-16 packing of its tiles' positions and the
blank position.  Base64 is used over base85 because its decoder is
far faster, which matters more than the extra bytes at this size.
"""

import base64
import gc
import heapq
import lzma
import os
import sys

# Table layout inside the decompressed stream: partitions in the
# order blocks, rows, columns, shifted blocks; each partition has
# three 4-tile groups (16**5 entries) and one 3-tile group (16**4),
# except shifted blocks whose 3-tile group is third.
_TABLE_SIZES = [1048576, 1048576, 1048576, 65536] * 3 + [
    1048576, 1048576, 65536, 1048576
]


def _load_tables():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "tables.txt"), "rb") as fh:
        raw = lzma.decompress(base64.b64decode(fh.read().strip()))
    tables = []
    offset = 0
    for size in _TABLE_SIZES:
        tables.append(raw[offset:offset + size])
        offset += size
    return tables


_TABLES = _load_tables()
# Primary partition: 2x2 blocks {1,2,5,6} {3,4,7,8} {9,10,13,14} {11,12,15}
_T0, _T1, _T2, _T3 = _TABLES[0:4]
# Lazy partitions: rows, columns, shifted blocks.
_R0, _R1, _R2, _R3 = _TABLES[4:8]
_C0, _C1, _C2, _C3 = _TABLES[8:12]
_F0, _F1, _F2, _F3 = _TABLES[12:16]

# Tile -> (primary group, nibble shift inside that group's index).
_TILE_GROUP = [0] * 16
_TILE_SHIFT = [0] * 16
for _gi, _tiles in enumerate(
        [[1, 2, 5, 6], [3, 4, 7, 8], [9, 10, 13, 14], [11, 12, 15]]):
    for _j, _t in enumerate(_tiles):
        _TILE_GROUP[_t] = _gi
        _TILE_SHIFT[_t] = 4 * _j

# Blank neighbours: (neighbour cell, index delta for 4-tile groups,
# index delta for the 3-tile group, bit shift of the neighbour cell).
_NEIGHBOURS = []
for _i in range(16):
    _r, _c = _i // 4, _i % 4
    _ns = []
    for _dr, _dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        _nr, _nc = _r + _dr, _c + _dc
        if 0 <= _nr < 4 and 0 <= _nc < 4:
            _nb = _nr * 4 + _nc
            _d = _nb - _i
            _ns.append((_nb, _d << 16, _d << 12, 4 * _nb))
    _NEIGHBOURS.append(tuple(_ns))


def _lazy_bound(posint, blank):
    """Max of the rows, columns and shifted-blocks partition bounds.

    posint packs the position of tile t in nibble t.
    """
    p1 = (posint >> 4) & 15
    p2 = (posint >> 8) & 15
    p3 = (posint >> 12) & 15
    p4 = (posint >> 16) & 15
    p5 = (posint >> 20) & 15
    p6 = (posint >> 24) & 15
    p7 = (posint >> 28) & 15
    p8 = (posint >> 32) & 15
    p9 = (posint >> 36) & 15
    p10 = (posint >> 40) & 15
    p11 = (posint >> 44) & 15
    p12 = (posint >> 48) & 15
    p13 = (posint >> 52) & 15
    p14 = (posint >> 56) & 15
    p15 = (posint >> 60) & 15
    b16 = blank << 16
    b12 = blank << 12
    rows = (_R0[b16 | p1 | p2 << 4 | p3 << 8 | p4 << 12]
            + _R1[b16 | p5 | p6 << 4 | p7 << 8 | p8 << 12]
            + _R2[b16 | p9 | p10 << 4 | p11 << 8 | p12 << 12]
            + _R3[b12 | p13 | p14 << 4 | p15 << 8])
    cols = (_C0[b16 | p1 | p5 << 4 | p9 << 8 | p13 << 12]
            + _C1[b16 | p2 | p6 << 4 | p10 << 8 | p14 << 12]
            + _C2[b16 | p3 | p7 << 4 | p11 << 8 | p15 << 12]
            + _C3[b12 | p4 | p8 << 4 | p12 << 8])
    shifted = (_F0[b16 | p2 | p3 << 4 | p6 << 8 | p7 << 12]
               + _F1[b16 | p10 | p11 << 4 | p14 << 8 | p15 << 12]
               + _F2[b12 | p1 | p5 << 4 | p9 << 8]
               + _F3[b16 | p4 | p8 << 4 | p12 << 8 | p13 << 12])
    bound = rows if rows > cols else cols
    return bound if bound > shifted else shifted


def solve(board):
    """Fewest single-tile slides that solve one board (list of 16)."""
    pos = [0] * 16
    for i, t in enumerate(board):
        pos[t] = i
    blank = pos[0]
    i0 = blank << 16 | pos[1] | pos[2] << 4 | pos[5] << 8 | pos[6] << 12
    i1 = blank << 16 | pos[3] | pos[4] << 4 | pos[7] << 8 | pos[8] << 12
    i2 = blank << 16 | pos[9] | pos[10] << 4 | pos[13] << 8 | pos[14] << 12
    i3 = blank << 12 | pos[11] | pos[12] << 4 | pos[15] << 8
    h0 = _T0[i0] + _T1[i1] + _T2[i2] + _T3[i3]
    if h0 == 0:
        return 0
    state0 = 0
    posint0 = 0
    for i, t in enumerate(board):
        state0 |= t << (4 * i)
    for t in range(16):
        posint0 |= pos[t] << (4 * t)
    # Heap entries: (f, -g, state, blank, group indices, primary h,
    # packed positions, lazy bound already evaluated).
    heap = [(h0, 0, state0, blank, (i0, i1, i2, i3), h0, posint0, 0)]
    seen = {state0: 0}
    push = heapq.heappush
    pop = heapq.heappop
    while heap:
        f, neg_g, state, blank, idx, h1, posint, evaluated = pop(heap)
        g = -neg_g
        if seen.get(state, 999) < g:
            continue
        if not evaluated:
            bound = _lazy_bound(posint, blank)
            if bound == 0:
                return g
            if g + bound > f:
                push(heap, (g + bound, neg_g, state, blank, idx, h1,
                            posint, 1))
                continue
        i0, i1, i2, i3 = idx
        base = h1 - _T0[i0] - _T1[i1] - _T2[i2] - _T3[i3]
        ng = g + 1
        shift_blank = 4 * blank
        for nb, d16, d12, shift_nb in _NEIGHBOURS[blank]:
            tile = (state >> shift_nb) & 15
            gi = _TILE_GROUP[tile]
            j0 = i0 + d16
            j1 = i1 + d16
            j2 = i2 + d16
            j3 = i3 + d12
            tile_delta = (blank - nb) << _TILE_SHIFT[tile]
            if gi == 0:
                j0 += tile_delta
            elif gi == 1:
                j1 += tile_delta
            elif gi == 2:
                j2 += tile_delta
            else:
                j3 += tile_delta
            nh1 = base + _T0[j0] + _T1[j1] + _T2[j2] + _T3[j3]
            nstate = state + (tile << shift_blank) - (tile << shift_nb)
            if seen.get(nstate, 999) <= ng:
                continue
            seen[nstate] = ng
            push(heap, (ng + nh1, -ng, nstate, nb, (j0, j1, j2, j3),
                        nh1,
                        posint + ((blank - nb) << (4 * tile))
                        + (nb - blank),
                        0))
    raise ValueError("unsolvable board")


def main():
    # The search allocates many short-lived tuples; cyclic GC only
    # adds pauses here, and the process exits after one file.
    gc.disable()
    if os.path.isdir("/input"):
        names = sorted(os.listdir("/input"))
        name = names[0]
        with open(os.path.join("/input", name), "r",
                  encoding="utf-8") as fh:
            numbers = [int(x) for x in fh.read().split()]
        answers = [str(solve(numbers[i:i + 16]))
                   for i in range(0, len(numbers), 16)]
        os.makedirs("/output", exist_ok=True)
        out_name = name[:-3] + ".out" if name.endswith(".in") \
            else name + ".out"
        with open(os.path.join("/output", out_name), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(answers) + "\n")
    else:
        numbers = [int(x) for x in sys.stdin.read().split()]
        answers = [str(solve(numbers[i:i + 16]))
                   for i in range(0, len(numbers), 16)]
        sys.stdout.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
