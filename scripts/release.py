"""Decide whether this workflow run makes a release, and publish it.

    python3 scripts/release.py plan      # is there anything to release?
    python3 scripts/release.py publish   # put the files in out/ on the release

A run releases for a pushed `v*` tag, and for a push to main whose version has no published
release yet (publishing it creates the tag on that commit). Never a version older than the
latest release. Everything comes from the runner's environment (GITHUB_REF, GITHUB_SHA, ...)
and `gh`; the answer goes to GITHUB_OUTPUT. `publish` asks everything again, since another run
may have released meanwhile, and uploads to a draft that is only published once it is complete:
installed copies never see a release with files missing.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the workflow runs this without installing the project

from grabbit import __version__  # noqa: E402
from scripts import check_version  # noqa: E402

MAIN = "refs/heads/main"
TAGS = "refs/tags/v"


def gh(*args: str) -> str:
    """Any failure ends the run: not knowing what is published must never publish."""
    return subprocess.run(["gh", *args], check=True, text=True, capture_output=True).stdout


def numbers(tag: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag)
    return match and tuple(map(int, match.groups()))


def releases(repo: str) -> list[dict]:
    """Every release. Drafts are only listed for a token that may write."""
    query = ".[] | {id, tag_name, draft, prerelease} | @json"
    out = gh("api", "--paginate", f"repos/{repo}/releases?per_page=100", "--jq", query)
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def tagged_commit(repo: str, tag: str) -> str | None:
    """The commit `tag` is on, or None if there is no such tag."""
    refs = json.loads(gh("api", f"repos/{repo}/git/matching-refs/tags/{tag}"))
    for ref in refs:  # the API matches by prefix: v1.0.1 also finds v1.0.10
        if ref["ref"] == f"refs/tags/{tag}":
            target = ref["object"]
            while target["type"] == "tag":  # an annotated tag points at the commit
                found = gh("api", f"repos/{repo}/git/tags/{target['sha']}")
                target = json.loads(found)["object"]
            return target["sha"]
    return None


def release_tag(event: str, ref: str) -> str | None:
    """The tag this run could release, or None for a run that never releases."""
    if ref.startswith(TAGS):
        tag = ref.removeprefix("refs/tags/")
    elif event == "push" and ref == MAIN:
        tag = f"v{__version__}"
    else:
        return None
    if problem := check_version.problem(tag):
        sys.exit(f"::error::{problem}")
    if not numbers(tag):
        sys.exit("::error::A version must be three numbers, as in 1.2.3.")
    return tag


def refusal(repo: str, tag: str, ref: str, sha: str, listed: list[dict]) -> str | None:
    """Why `tag` must not be released from this commit, or None if it may be."""
    published = [r["tag_name"] for r in listed if not r["draft"]]
    if tag in published:
        return f"{tag} is already published; leaving its files as they are."
    stable = [r["tag_name"] for r in listed if not (r["draft"] or r["prerelease"])]
    newer = [t for t in stable if (found := numbers(t)) and found > numbers(tag)]
    if newer:
        return f"{max(newer, key=numbers)} is already out: not releasing the older {tag}."
    if ref == MAIN and tagged_commit(repo, tag) not in (None, sha):
        return (
            f"The tag {tag} is on another commit and has no release. Re-run that tag's run,"
            " delete the tag, or raise the version."
        )
    return None


def output(name: str, value: bool) -> None:
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        file.write(f"{name}={'true' if value else 'false'}\n")


def plan(repo: str, ref: str, sha: str, tag: str | None) -> None:
    release = tag is not None
    # A tag's run always builds signed files; publish() decides what to do with them.
    if release and ref == MAIN:
        if reason := refusal(repo, tag, ref, sha, releases(repo)):
            print(f"::notice::{reason}")
            release = False
    output("release", release)


def publish(repo: str, ref: str, sha: str, tag: str | None, out: Path) -> None:
    if tag is None:
        sys.exit("::error::Only a v* tag or a push to main releases.")
    listed = releases(repo)
    if reason := refusal(repo, tag, ref, sha, listed):
        print(f"::notice::{reason}")
        # the Firefox job may still have work to do on a published release of this version
        output("published", any(r["tag_name"] == tag and not r["draft"] for r in listed))
        return
    files = sorted(file for file in out.iterdir() if file.is_file())
    if not {"SHA256SUMS", "SHA256SUMS.sig"} <= {file.name for file in files}:
        sys.exit("::error::The checksums or their signature are missing: not releasing.")
    for stale in listed:  # what an earlier, failed run left behind
        if stale["draft"] and stale["tag_name"] == tag:
            gh("api", "--method", "DELETE", f"repos/{repo}/releases/{int(stale['id'])}")
    # a tag's run must find its tag; main's run has the release make it, on this very commit
    where = ["--verify-tag"] if ref.startswith(TAGS) else ["--target", sha]
    gh("release", "create", tag, *map(str, files), "--repo", repo, "--draft",
       "--title", tag, "--generate-notes", *where)  # fmt: skip
    query = ".assets[] | [.name, .size] | @json"
    found = gh("release", "view", tag, "--repo", repo, "--json", "assets", "--jq", query)
    uploaded = dict(json.loads(line) for line in found.splitlines() if line.strip())
    if uploaded != {file.name: file.stat().st_size for file in files}:
        sys.exit(f"::error::The draft of {tag} does not hold every file: not publishing it.")
    gh("release", "edit", tag, "--repo", repo, "--draft=false", "--latest")
    print(f"Published {tag}.")
    output("published", True)


def main(argv: list[str]) -> None:
    [command] = argv
    env = os.environ
    repo, ref, sha = env["GITHUB_REPOSITORY"], env["GITHUB_REF"], env["GITHUB_SHA"]
    tag = release_tag(env["GITHUB_EVENT_NAME"], ref)
    if command == "plan":
        plan(repo, ref, sha, tag)
    elif command == "publish":
        publish(repo, ref, sha, tag, Path("out"))
    else:
        sys.exit(f"Unknown command {command!r}.")


if __name__ == "__main__":
    main(sys.argv[1:])
