"""Patches between two builds of a large data file: what a returning visitor downloads instead.

A build changes few records but nearly every file, as one record less moves all that follow. A patch
turns the unzipped old file into the unzipped new one with "insert these bytes, then copy that many
from there", and is itself gzipped: site_assets/fetch_once.js applies it with nothing but the
browser's own gunzip. Layout, little-endian: uint32 steps, uint32 size of the new file, then three
int32 columns (bytes to insert, how far to move in the old file, bytes to copy), then the inserts.
"""

from __future__ import annotations

import gzip

import numpy as np

BLOCK = 32  # a copy starts where this many bytes match
CHUNK = 1 << 23  # windows hashed at a time
FACTOR = 0x9E3779B97F4A7C15


def _hashes(a: np.ndarray) -> np.ndarray:
    """A 64-bit hash of every BLOCK-long window of ``a``."""
    h, width, factor = a.astype(np.uint64), 1, FACTOR
    while width < BLOCK:
        h = h[:-width] + h[width:] * np.uint64(factor)
        width, factor = width * 2, factor * factor % 2**64
    return h


def _chunks(a: np.ndarray):
    for s in range(0, len(a) - BLOCK + 1, CHUNK):
        yield s, _hashes(a[s : s + CHUNK + BLOCK - 1])


def _same(a: np.ndarray, b: np.ndarray) -> int:
    """How many bytes ``a`` and ``b`` share from the start."""
    n, k, step = min(len(a), len(b)), 0, 64
    while k < n:
        diff = a[k : min(n, k + step)] != b[k : min(n, k + step)]
        at = int(diff.argmax())
        if diff[at]:
            return k + at
        k, step = k + len(diff), step * 4
    return n


def _matches(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where in ``b`` a window equals one of ``a``'s blocks, and where that block is."""
    blocks = [h[::BLOCK] for _, h in _chunks(a)]
    if not blocks:
        return np.empty(0, np.int64), np.empty(0, np.int64)
    known, first = np.unique(np.concatenate(blocks), return_index=True)
    at, source = [np.empty(0, np.int64)], [np.empty(0, np.int64)]
    for s, h in _chunks(b):
        i = np.minimum(np.searchsorted(known, h), len(known) - 1)
        hit = np.flatnonzero(known[i] == h)
        at.append(hit + s)
        source.append(first[i[hit]] * BLOCK)
    return np.concatenate(at), np.concatenate(source)


def make(old: bytes, new: bytes) -> bytes:
    """The gzipped patch from ``old`` to ``new``, both unzipped."""
    a, b = np.frombuffer(old, np.uint8), np.frombuffer(new, np.uint8)
    at, source = _matches(a, b)
    steps, inserts, x, done, end = [], [], 0, 0, 0  # b is written up to done, a was read up to end
    while (x := max(x, int(np.searchsorted(at, done)))) < len(at):
        j, i = int(at[x]), int(source[x])
        on = end + j - done  # carrying on past a changed value beats another block with these bytes
        if _same(a[on : on + BLOCK], b[j : j + BLOCK]) == BLOCK:
            i = on
        back = min(BLOCK, i, j - done)
        back = _same(a[i - back : i][::-1], b[j - back : j][::-1])
        i, j = i - back, j - back
        n = _same(a[i:], b[j:])
        if n < BLOCK:  # two windows with one hash
            x += 1
            continue
        steps.append((j - done, i - end, n))
        inserts.append(b[done:j])
        done, end = j + n, i + n
    steps.append((len(b) - done, 0, 0))
    inserts.append(b[done:])
    head = np.array([len(steps), len(b)], "<u4").tobytes()
    body = np.array(steps, "<i4").T.tobytes() + np.concatenate(inserts).tobytes()
    return gzip.compress(head + body, 9, mtime=0)


def apply(old: bytes, patch: bytes) -> bytes:
    """The new file; the pages do this in fetch_once.js."""
    p = gzip.decompress(patch)
    k = int(np.frombuffer(p, "<u4", 1)[0])
    steps = np.frombuffer(p, "<i4", 3 * k, 8).reshape(3, k).T.tolist()
    at, end, out = 8 + 12 * k, 0, []
    for insert, move, copy in steps:
        end += move
        out += [p[at : at + insert], old[end : end + copy]]
        at, end = at + insert, end + copy
    return b"".join(out)
