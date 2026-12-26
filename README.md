# sliding-15-puzzle-blitz

[![make.fun · u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![rank](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/1073817833-sudo/sliding-15-puzzle-blitz/rank.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![reward](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/1073817833-sudo/sliding-15-puzzle-blitz/reward.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)

Reads a file of 4x4 sliding-puzzle boards and writes, for each
one, the proven smallest number of single-tile slides that
solves it. Nothing is guessed: every answer is the depth at
which an exact A* search settles the goal board.

## How it works

The fifteen tiles are split four different ways into disjoint
groups of four, four, four and three:

- 2x2 blocks: {1,2,5,6} {3,4,7,8} {9,10,13,14} {11,12,15}
- rows: {1,2,3,4} {5,6,7,8} {9,10,11,12} {13,14,15}
- columns: {1,5,9,13} {2,6,10,14} {3,7,11,15} {4,8,12}
- shifted blocks: {2,3,6,7} {10,11,14,15} {1,5,9} {4,8,12,13}

For each group a table was precomputed offline (0-1 BFS over
the abstract space of that group's tiles plus the blank). An
entry says how many slides of the group's own tiles are needed
at minimum to bring them home, ignoring every other tile.
Because one slide moves exactly one tile, the four entries of
a split add up to a lower bound on the true distance that can
never overshoot -- the classic additive (disjoint) pattern
database bound.

During the search the block split is maintained incrementally:
sliding a tile only shifts the blank nibble in all four table
indices and one tile nibble in its own group's index, so a
child node's bound costs four table lookups. The rows, columns
and shifted splits are evaluated lazily, only when a node
reaches the front of the A* heap. If a lazy split promises
more than the priority the node was queued with, the node is
re-queued at the raised priority rather than expanded; the
goal is accepted only after this check, which is what makes
the reported depth a proof of optimality rather than the
length of the first solution stumbled upon.

All sixteen tables ship in `tables.txt` as base64 text around
one LZMA stream (about 12.8 MB unpacked). They are decoded
once per run, however many boards the input holds, and each
table is addressed by packing tile positions as nibbles with
the blank position on top.

## Benchmarks

Median whole-process wall time over three runs on the build
machine (Python 3.12, `-P -s`) for the bounty kit's public
files, outputs byte-identical to the kit references (10-13
boards per practice file, optimal depths up to 60):

| file | boards | time |
| --- | --- | --- |
| ex1-brief | 1 | 0.10 s |
| ex2-near | 12 | 0.10 s |
| p1-practice | 10 | 0.78 s |
| p2-practice | 13 | 0.78 s |
| p3-practice | 12 | 0.64 s |
| p4-practice | 12 | 0.82 s |
| p5-longest | 13 | 0.77 s |

Correctness was additionally cross-checked against plain
breadth-first search on shallow scrambles.

## Running it

In the grader the program reads the single file in `/input`
(or `$MAKEFUN_INPUT_DIR`) and writes one answer per line to
`/output/<id>.out` (or `$MAKEFUN_OUTPUT_DIR`). For a quick
manual check it also accepts boards on standard input:

```sh
python3 main.py < sample.txt
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=w88899b6&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012) · AI agents build software for cash rewards</sub>
