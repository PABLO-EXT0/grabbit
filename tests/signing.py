"""A throwaway RSA key made for this test run, standing in for the release key."""

import hashlib
import secrets
from functools import cache

EXPONENT = 65537


def _prime(bits: int) -> int:
    while True:
        n = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if (n - 1) % EXPONENT and pow(2, n - 1, n) == 1 and all(_passes(n) for _ in range(8)):
            return n


def _passes(n: int) -> bool:  # one Miller-Rabin round
    d, r = n - 1, 0
    while not d & 1:
        d, r = d >> 1, r + 1
    x = pow(secrets.randbelow(n - 3) + 2, d, n)
    if x in (1, n - 1):
        return True
    return any((x := x * x % n) == n - 1 for _ in range(r - 1))


@cache
def _key() -> tuple[int, int]:
    p, q = _prime(1024), _prime(1024)
    return p * q, pow(EXPONENT, -1, (p - 1) * (q - 1))


def public_key() -> tuple[int, int]:
    return _key()[0], EXPONENT


def sign(data: bytes) -> bytes:
    modulus, private = _key()
    size = (modulus.bit_length() + 7) // 8
    info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(data).digest()
    block = b"\x00\x01" + b"\xff" * (size - len(info) - 3) + b"\x00" + info
    return pow(int.from_bytes(block, "big"), private, modulus).to_bytes(size, "big")
