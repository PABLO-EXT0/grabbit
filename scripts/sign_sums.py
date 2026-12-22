"""Sign a release's SHA256SUMS with the Android release key: writes SHA256SUMS.sig beside it.

    python3 scripts/sign_sums.py out/SHA256SUMS

Needs `keytool` and `openssl`, and in the environment ANDROID_KEYSTORE_BASE64 and
GRABBIT_KEYSTORE_PASSWORD (GRABBIT_KEY_ALIAS and GRABBIT_KEY_PASSWORD default to "grabbit" and
the keystore's password, as in the Android build). Fails, writing nothing, unless the signature
verifies with the public key built into the app: a release it would refuse is never published.
"""

import base64
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the workflow runs this without installing the project

from grabbit.core import signature  # noqa: E402


def _run(command: list[str], env: dict, data: bytes | None = None) -> bytes:
    done = subprocess.run(command, input=data, env=env, capture_output=True)
    if done.returncode:  # never stdout: it may be the private key
        sys.exit(f"::error::{command[0]} failed: {done.stderr.decode(errors='replace')[-500:]}")
    return done.stdout


def sign(sums: Path) -> bytes:
    """The signature of `sums`, checked against the app's public key."""
    keystore = os.environ.get("ANDROID_KEYSTORE_BASE64", "")
    password = os.environ.get("GRABBIT_KEYSTORE_PASSWORD", "")
    if not keystore or not password:
        sys.exit("::error::The secrets ANDROID_KEYSTORE_BASE64 and ..._PASSWORD are needed.")
    env = os.environ | {
        "GRABBIT_KEYSTORE_PASSWORD": password,
        "GRABBIT_KEY_PASSWORD": os.environ.get("GRABBIT_KEY_PASSWORD") or password,
    }
    alias = os.environ.get("GRABBIT_KEY_ALIAS") or "grabbit"
    with tempfile.TemporaryDirectory() as folder:
        store, pkcs12 = Path(folder, "release.jks"), Path(folder, "release.p12")
        store.write_bytes(base64.b64decode(keystore))
        # openssl can't read a Java keystore; the copy stays encrypted with the same password
        _run(
            [
                *("keytool", "-importkeystore", "-noprompt", "-srcalias", alias),
                *("-srckeystore", str(store), "-destkeystore", str(pkcs12)),
                *("-deststoretype", "PKCS12", "-srcstorepass:env", "GRABBIT_KEYSTORE_PASSWORD"),
                *("-srckeypass:env", "GRABBIT_KEY_PASSWORD"),
                *("-deststorepass:env", "GRABBIT_KEYSTORE_PASSWORD"),
                *("-destkeypass:env", "GRABBIT_KEYSTORE_PASSWORD"),
            ],
            env,
        )
        key = _run(
            ["openssl", "pkcs12", "-in", str(pkcs12), "-nocerts", "-nodes",
             "-passin", "env:GRABBIT_KEYSTORE_PASSWORD"],
            env,
        )  # fmt: skip
        made = _run(["openssl", "dgst", "-sha256", "-sign", "/dev/stdin", str(sums)], env, key)
    if not signature.verify(sums.read_bytes(), made):
        sys.exit("::error::This key is not the one the app trusts: not publishing.")
    return made


def main(argv: list[str]) -> None:
    [name] = argv
    sums = Path(name)
    made = sign(sums)
    sums.with_name(sums.name + ".sig").write_bytes(made)
    print(f"Signed {sums.name}.")


if __name__ == "__main__":
    main(sys.argv[1:])
