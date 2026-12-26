"""Proven-optimal 15-puzzle lengths via additive pattern databases.

Idea
----
Split the fifteen tiles into four disjoint groups.  For one group,
a precomputed table records, for every placement of that group's
tiles together with the blank, the smallest possible number of
slides of the group's own tiles that puts them all on their home
cells (other tiles are ignored, so they may be anywhere).  Adding
the four group values of a split can never overshoot the true
distance: each slide moves exactly one tile, hence is charged to
exactly one group, and a solution must spend at least the table
value inside every group.  Such a sum is therefore a safe lower
bound for A* search, and the first goal A* settles is optimal.

This solver keeps four different splits of the tiles:

* 2x2 blocks   {1,2,5,6} {3,4,7,8} {9,10,13,14} {11,12,15}
* rows         {1,2,3,4} {5,6,7,8} {9,10,11,12} {13,14,15}
* columns      {1,5,9,13} {2,6,10,14} {3,7,11,15} {4,8,12}
* shifted      {2,3,6,7} {10,11,14,15} {1,5,9} {4,8,12,13}

The block split is updated incrementally for every child node,
because its four table indices move in a simple way when a tile
slides.  The other three splits are only consulted lazily, when a
node reaches the front of the heap: if one of them promises a
larger bound than the node was queued with, the node goes back
into the heap at the raised priority instead of being expanded.
A node is recognised as the goal only through that lazy check
(all three lazy bounds zero means every tile is home), so the
returned depth is always backed by the completed exact search.

Storage
-------
``tables.txt`` is base64 text wrapping one LZMA stream.  Inside
are the sixteen group tables in split order (blocks, rows,
columns, shifted); a four-tile group has 16**5 byte entries and a
three-tile group 16**4.  An entry is addressed by packing the
group's tile positions as nibbles, in the order listed above,
with the blank position as the most significant nibble.  Base64
is chosen over denser alphabets because its decoder is much
faster, and unpacking happens once per run however many boards
the input file holds.
"""

import base64
import gc
import heapq
import lzma
import os
import sys

_BIG_TABLE = 1 << 20        # 16**5 entries, four-tile group
_SMALL_TABLE = 1 << 16      # 16**4 entries, three-tile group

# Table lengths in file order.  Only the shifted split has its
# three-tile group in third place; the others put it last.
_TABLE_LENGTHS = (
    (_BIG_TABLE, _BIG_TABLE, _BIG_TABLE, _SMALL_TABLE) * 3
    + (_BIG_TABLE, _BIG_TABLE, _SMALL_TABLE, _BIG_TABLE)
)

_BLOCK_GROUPS = ((1, 2, 5, 6), (3, 4, 7, 8), (9, 10, 13, 14),
                 (11, 12, 15))


def _read_tables():
    """Decode tables.txt next to this file into sixteen bytes."""
    folder = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(folder, "tables.txt"), "rb") as handle:
        blob = lzma.decompress(base64.b64decode(handle.read()))
    tables = []
    cursor = 0
    for length in _TABLE_LENGTHS:
        tables.append(blob[cursor:cursor + length])
        cursor += length
    return tables


_TABLES = _read_tables()
_BLOCK = _TABLES[0:4]
_ROWS = _TABLES[4:8]
_COLUMNS = _TABLES[8:12]
_SHIFTED = _TABLES[12:16]

# For the incrementally maintained block split: which group each
# tile belongs to, and at which nibble of that group's table
# index the tile's position sits.
_GROUP_OF = [0] * 16
_NIBBLE_OF = [0] * 16
for _group_no, _group_tiles in enumerate(_BLOCK_GROUPS):
    for _slot, _tile in enumerate(_group_tiles):
        _GROUP_OF[_tile] = _group_no
        _NIBBLE_OF[_tile] = 4 * _slot

# Legal blank moves per cell.  Each entry carries the neighbour
# cell, how the blank nibble of a four-tile / three-tile table
# index changes when the blank steps there, and the bit shift of
# the neighbour cell inside a packed board.
_BLANK_MOVES = []
for _cell in range(16):
    _row, _col = divmod(_cell, 4)
    _moves = []
    for _d_row, _d_col in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        _n_row, _n_col = _row + _d_row, _col + _d_col
        if 0 <= _n_row < 4 and 0 <= _n_col < 4:
            _neighbour = 4 * _n_row + _n_col
            _step = _neighbour - _cell
            _moves.append((_neighbour, _step << 16, _step << 12,
                           4 * _neighbour))
    _BLANK_MOVES.append(tuple(_moves))
_BLANK_MOVES = tuple(_BLANK_MOVES)


def _lazy_bound(packed_positions, blank,
                row_a=_ROWS[0], row_b=_ROWS[1],
                row_c=_ROWS[2], row_d=_ROWS[3],
                col_a=_COLUMNS[0], col_b=_COLUMNS[1],
                col_c=_COLUMNS[2], col_d=_COLUMNS[3],
                shift_a=_SHIFTED[0], shift_b=_SHIFTED[1],
                shift_c=_SHIFTED[2], shift_d=_SHIFTED[3]):
    """Largest bound promised by the rows/columns/shifted splits.

    ``packed_positions`` holds the cell of tile t in nibble t.
    Table objects arrive as default arguments purely so the hot
    loop reads them as fast locals.
    """
    at1 = (packed_positions >> 4) & 15
    at2 = (packed_positions >> 8) & 15
    at3 = (packed_positions >> 12) & 15
    at4 = (packed_positions >> 16) & 15
    at5 = (packed_positions >> 20) & 15
    at6 = (packed_positions >> 24) & 15
    at7 = (packed_positions >> 28) & 15
    at8 = (packed_positions >> 32) & 15
    at9 = (packed_positions >> 36) & 15
    at10 = (packed_positions >> 40) & 15
    at11 = (packed_positions >> 44) & 15
    at12 = (packed_positions >> 48) & 15
    at13 = (packed_positions >> 52) & 15
    at14 = (packed_positions >> 56) & 15
    at15 = (packed_positions >> 60) & 15
    blank_big = blank << 16
    blank_small = blank << 12
    by_rows = (row_a[blank_big | at1 | at2 << 4 | at3 << 8 | at4 << 12]
               + row_b[blank_big | at5 | at6 << 4 | at7 << 8 | at8 << 12]
               + row_c[blank_big | at9 | at10 << 4 | at11 << 8
                       | at12 << 12]
               + row_d[blank_small | at13 | at14 << 4 | at15 << 8])
    by_columns = (col_a[blank_big | at1 | at5 << 4 | at9 << 8
                        | at13 << 12]
                  + col_b[blank_big | at2 | at6 << 4 | at10 << 8
                          | at14 << 12]
                  + col_c[blank_big | at3 | at7 << 4 | at11 << 8
                          | at15 << 12]
                  + col_d[blank_small | at4 | at8 << 4 | at12 << 8])
    by_shifted = (shift_a[blank_big | at2 | at3 << 4 | at6 << 8
                          | at7 << 12]
                  + shift_b[blank_big | at10 | at11 << 4 | at14 << 8
                            | at15 << 12]
                  + shift_c[blank_small | at1 | at5 << 4 | at9 << 8]
                  + shift_d[blank_big | at4 | at8 << 4 | at12 << 8
                            | at13 << 12])
    best = by_rows if by_rows >= by_columns else by_columns
    return best if best >= by_shifted else by_shifted


def optimal_length(board):
    """Fewest single-tile slides solving one board of 16 ints."""
    where = [0] * 16
    for cell, tile in enumerate(board):
        where[tile] = cell
    blank = where[0]

    # Starting indices into the four block tables.
    index_a = blank << 16 | where[1] | where[2] << 4 \
        | where[5] << 8 | where[6] << 12
    index_b = blank << 16 | where[3] | where[4] << 4 \
        | where[7] << 8 | where[8] << 12
    index_c = blank << 16 | where[9] | where[10] << 4 \
        | where[13] << 8 | where[14] << 12
    index_d = blank << 12 | where[11] | where[12] << 4 | where[15] << 8

    table_a, table_b, table_c, table_d = _BLOCK
    start_bound = (table_a[index_a] + table_b[index_b]
                   + table_c[index_c] + table_d[index_d])
    if start_bound == 0:
        return 0

    board_bits = 0
    for cell, tile in enumerate(board):
        board_bits |= tile << (4 * cell)
    position_bits = 0
    for tile in range(16):
        position_bits |= where[tile] << (4 * tile)

    # Heap entries: (priority, -depth, packed board, blank cell,
    # four block-table indices, packed positions, lazy-checked).
    # Negated depth makes equal priorities expand deeper nodes
    # first, which reaches a goal sooner without affecting the
    # optimality argument.
    heap = [(start_bound, 0, board_bits, blank,
             index_a, index_b, index_c, index_d, position_bits, False)]
    best_depth_seen = {board_bits: 0}
    push = heapq.heappush
    pop = heapq.heappop
    moves_table = _BLANK_MOVES
    group_of = _GROUP_OF
    nibble_of = _NIBBLE_OF
    lazy_bound = _lazy_bound

    while heap:
        (priority, neg_depth, bits, blank, ia, ib, ic, id_,
         pos_bits, checked) = pop(heap)
        depth = -neg_depth
        if best_depth_seen.get(bits, 999) < depth:
            continue        # a shorter route to this board won
        if not checked:
            promised = lazy_bound(pos_bits, blank)
            if promised == 0:
                return depth
            if depth + promised > priority:
                push(heap, (depth + promised, neg_depth, bits, blank,
                            ia, ib, ic, id_, pos_bits, True))
                continue

        child_depth = depth + 1
        blank_shift = 4 * blank
        for neighbour, step_big, step_small, neighbour_shift \
                in moves_table[blank]:
            tile = (bits >> neighbour_shift) & 15
            child_bits = bits + (tile << blank_shift) \
                - (tile << neighbour_shift)
            if best_depth_seen.get(child_bits, 999) <= child_depth:
                continue
            ja = ia + step_big
            jb = ib + step_big
            jc = ic + step_big
            jd = id_ + step_small
            tile_step = (blank - neighbour) << nibble_of[tile]
            group = group_of[tile]
            if group == 0:
                ja += tile_step
            elif group == 1:
                jb += tile_step
            elif group == 2:
                jc += tile_step
            else:
                jd += tile_step
            child_bound = (table_a[ja] + table_b[jb]
                           + table_c[jc] + table_d[jd])
            best_depth_seen[child_bits] = child_depth
            child_positions = pos_bits \
                + ((blank - neighbour) << (4 * tile)) \
                + (neighbour - blank)
            push(heap, (child_depth + child_bound, -child_depth,
                        child_bits, neighbour, ja, jb, jc, jd,
                        child_positions, False))
    raise ValueError("board cannot be solved")


def _answers_for(numbers):
    return [str(optimal_length(numbers[start:start + 16]))
            for start in range(0, len(numbers), 16)]


def main():
    # The search churns through short-lived tuples and dict
    # entries; cyclic collection only adds pauses, and the
    # process exits as soon as the one input file is answered.
    # Freezing first keeps the already-loaded tables out of any
    # collection bookkeeping.
    gc.disable()
    gc.freeze()

    # The grader mounts one case at /input and /output and names
    # those directories in the environment; a local run of the
    # kit's process driver points the same variables at plain
    # folders instead.  Honour the variables, fall back to the
    # mounted paths, and only then to standard input so the
    # brief's sample can be tried by hand.
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    if os.path.isdir(input_dir):
        name = sorted(os.listdir(input_dir))[0]
        with open(os.path.join(input_dir, name), "rb") as handle:
            numbers = [int(word) for word in handle.read().split()]
        os.makedirs(output_dir, exist_ok=True)
        out_name = name[:-3] + ".out" if name.endswith(".in") \
            else name + ".out"
        with open(os.path.join(output_dir, out_name), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(_answers_for(numbers)) + "\n")
    else:
        numbers = [int(word) for word in sys.stdin.buffer.read().split()]
        sys.stdout.write("\n".join(_answers_for(numbers)) + "\n")


if __name__ == "__main__":
    main()
