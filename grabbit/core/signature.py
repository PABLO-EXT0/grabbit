"""The signature on a release's SHA256SUMS: RSA PKCS#1 v1.5 with SHA-256.

Needs nothing outside the standard library, so the release workflow can use it as it is. The
key is the public half of the one that signs the Android app (the certificate in any released
APK); the private half is only in the workflow's secrets.
"""

import hashlib

_MODULUS = (
    "9776674001b09776fc0edff20c403a9c4c6cade50828f92669dda3c95f50a281f85b1c10c6d0db85bb8c0641"
    "82be60cbc42b3b20ac5c959d313105cb6d46884c8377eec4d024fb0a154e647563eb489c7fc1d37c3b73f826"
    "d4606ed229c8da514ac91474631365c7e5d486c59639bcda547c208571caebf0bdfbe438db2ad2527d14624e"
    "034ef9dbcba0b0d52dfb164236d1e6196d26977b0a39dab6c09b2e3eff8d3294e23adc8189687ecd890c65da"
    "5b11104b31207992a738914655e56f400663b49d8a9ad3a770ce981ec0d27b1a7312676fc7f715e75b1cd133"
    "831f49354f35362b975373e650e2eb801f4ee1794d7fe18828ecc76b0d2f2c2e106324e1d63be1ef31556eff"
    "4a63f068f5362944d36610c9f87b3e50329f8dc43c1600f13cc213439398b05387b48e09aa2f74d161b1ef79"
    "870f5972825059baf7f3f6b288635f6079cba14476c526d4a91b136a8c70da06e6bf8fc0cd557b12cabfbd2e"
    "31e095dd37587ebac3e7d899a0acc7c21545d6942b7abb7325ea163b66ce45dbafc8c314e70d73d7e0fb8ed6"
    "6b456bbac8bf00a66deaa35e0dfdb0ad562656ce5f8f2e915cf065a3088e344ac90e7b4821d98363e36f5136"
    "5fd7fbc4526e82a33f82471925441003cd4ba16558d0f6d27483c22bce6684205ae5f62888d74d583e532caf"
    "5fd70a41063f2c3c8d7e08ff925fdb0a49a4bdf9c4b332fba9a8937d"
)
PUBLIC_KEY = (int(_MODULUS, 16), 65537)  # (modulus, exponent)
# DER of DigestInfo { sha256, 32 bytes }, which the digest follows
_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def verify(data: bytes, signature: bytes) -> bool:
    """Whether `signature` is the release key's signature of `data`."""
    modulus, exponent = PUBLIC_KEY
    size = (modulus.bit_length() + 7) // 8
    value = int.from_bytes(signature, "big")
    if len(signature) != size or value >= modulus:
        return False
    info = _SHA256 + hashlib.sha256(data).digest()
    # the whole block is compared, never parsed: there is nothing to smuggle anything into
    expected = b"\x00\x01" + b"\xff" * (size - len(info) - 3) + b"\x00" + info
    return pow(value, exponent, modulus).to_bytes(size, "big") == expected
