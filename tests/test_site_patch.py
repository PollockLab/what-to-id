"""A patch gives the new file back byte for byte, whatever changed."""

import gzip
import random

import pytest

from what_to_id import site_patch

R = random.Random(3)
A = R.randbytes(50_000)
SHIFTED = b"".join(A[i : i + 97] for i in range(0, 50_000, 101))  # a record less in many places
CASES = {
    "same": (A, A),
    "empty old": (b"", A),
    "empty new": (A, b""),
    "both empty": (b"", b""),
    "shorter than a block": (b"abc", b"abd"),
    "one byte in place": (A, A[:20_000] + b"!" + A[20_001:]),
    "one removed": (A, A[:20_000] + A[20_004:]),
    "one added": (A, A[:20_000] + b"four" + A[20_000:]),
    "parts swapped": (A, A[30_000:] + A[:30_000]),
    "many removed": (A, SHIFTED),
    "one value throughout": (bytes(9_000), bytes(12_345)),
    "nothing shared": (A, R.randbytes(40_000)),
}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("chunk", [64, site_patch.CHUNK])
def test_the_new_file_comes_back(case, chunk, monkeypatch):
    monkeypatch.setattr(site_patch, "CHUNK", chunk)
    old, new = CASES[case]
    assert site_patch.apply(old, site_patch.make(old, new)) == new


def test_a_small_change_makes_a_small_patch():
    for case in ("same", "one byte in place", "one removed", "one added", "parts swapped"):
        assert len(site_patch.make(*CASES[case])) < 200, case
    assert len(site_patch.make(*CASES["many removed"])) < len(gzip.compress(SHIFTED)) / 4


def test_two_windows_with_one_hash_do_not_stall_it(monkeypatch):
    hashes = site_patch._hashes
    monkeypatch.setattr(site_patch, "_hashes", lambda a: hashes(a) % 7)
    old, new = A[:2_000], A[:900] + b"!" + A[900:2_000]
    assert site_patch.apply(old, site_patch.make(old, new)) == new
