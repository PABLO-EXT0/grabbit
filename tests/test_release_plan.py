"""Which runs of the workflow publish a release, and what `gh` is told then."""

import json
import subprocess

import pytest

import grabbit
from scripts import release

SHA = "a" * 40
TAG = f"v{grabbit.__version__}"


def entry(tag, draft=False, prerelease=False, ident=1):
    return {"id": ident, "tag_name": tag, "draft": draft, "prerelease": prerelease}


class GitHub:
    """Stands in for `gh`."""

    def __init__(self, releases=(), tags=None, lose=()):
        self.releases, self.tags, self.lose = list(releases), dict(tags or {}), lose
        self.calls, self.assets = [], {}

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ("api", "--paginate"):
            return "".join(json.dumps(r) + "\n" for r in self.releases)
        if args[0] == "api" and "matching-refs" in args[1]:
            return json.dumps(
                [
                    {"ref": f"refs/tags/{t}", "object": {"type": "commit", "sha": s}}
                    for t, s in self.tags.items()
                ]
            )
        if args[:2] == ("release", "create"):
            for name in args[3 : args.index("--repo")]:
                path = release.Path(name)
                if path.name not in self.lose:
                    self.assets[path.name] = path.stat().st_size
        if args[:2] == ("release", "view"):
            return "".join(json.dumps(item) + "\n" for item in self.assets.items())
        return ""

    def did(self, *start):
        return [c for c in self.calls if c[: len(start)] == start]


@pytest.fixture
def run(monkeypatch, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    for name in ("SHA256SUMS", "SHA256SUMS.sig", "Grabbit-Setup.exe"):
        (out / name).write_text(name)
    result = tmp_path / "output"
    monkeypatch.chdir(tmp_path)

    def go(command, github, ref="refs/heads/main", event="push"):
        result.write_text("")
        monkeypatch.setattr(release, "gh", github)
        for name, value in (
            ("GITHUB_REPOSITORY", "o/r"),
            ("GITHUB_REF", ref),
            ("GITHUB_SHA", SHA),
            ("GITHUB_EVENT_NAME", event),
            ("GITHUB_OUTPUT", str(result)),
        ):
            monkeypatch.setenv(name, value)
        release.main([command])
        return result.read_text().strip()

    return go


@pytest.mark.parametrize(
    ("event", "ref"),
    [
        ("pull_request", "refs/pull/1/merge"),
        ("push", "refs/heads/feature"),
        ("workflow_dispatch", "refs/heads/main"),
    ],
)
def test_other_runs_release_nothing_and_ask_nothing(run, event, ref):
    github = GitHub()
    assert run("plan", github, ref, event) == "release=false"
    assert github.calls == []
    with pytest.raises(SystemExit):
        run("publish", github, ref, event)
    assert github.calls == []


@pytest.mark.parametrize(
    ("releases", "tags", "expected"),
    [
        ([], {}, "true"),
        ([entry("v0.0.1")], {}, "true"),
        ([entry(TAG, draft=True)], {}, "true"),  # a failed run's leftover
        ([entry("v999.0.0", prerelease=True)], {}, "true"),
        ([entry("v999.0.0", draft=True)], {}, "true"),
        ([entry(TAG)], {}, "false"),
        ([entry("v999.0.0")], {}, "false"),
        ([], {TAG: SHA}, "true"),
        ([], {TAG: "b" * 40}, "false"),
        ([], {TAG + "0": "b" * 40}, "true"),
    ],
)
def test_what_a_push_to_main_releases(run, releases, tags, expected):
    assert run("plan", GitHub(releases, tags)) == f"release={expected}"


def test_main_publishes_a_complete_draft_on_its_commit(run):
    github = GitHub([entry(TAG, draft=True, ident=7), entry("v0.0.1")])
    assert run("publish", github) == "published=true"
    assert github.did("api", "--method", "DELETE") == [
        ("api", "--method", "DELETE", "repos/o/r/releases/7")
    ]
    [create] = github.did("release", "create")
    assert "--draft" in create and create[create.index("--target") + 1] == SHA
    assert github.calls[-1][:3] == ("release", "edit", TAG)
    assert "--draft=false" in github.calls[-1]


def test_a_tag_is_still_released(run):
    github = GitHub(tags={TAG: SHA})
    assert run("publish", github, f"refs/tags/{TAG}") == "published=true"
    [create] = github.did("release", "create")
    assert "--verify-tag" in create and "--target" not in create


def test_a_tag_that_is_not_the_version_fails(run):
    with pytest.raises(SystemExit):
        run("plan", GitHub(), "refs/tags/v0.0.1")


def test_a_missing_file_is_never_published(run):
    github = GitHub(lose=("Grabbit-Setup.exe",))
    with pytest.raises(SystemExit):
        run("publish", github)
    assert not github.did("release", "edit")


@pytest.mark.parametrize(("tag", "published"), [(TAG, "true"), ("v999.0.0", "false")])
def test_publishing_again_or_behind_changes_nothing(run, tag, published):
    github = GitHub([entry(tag)])
    assert run("publish", github) == f"published={published}"
    assert all(call[0] == "api" and call[1] != "--method" for call in github.calls)


def test_an_unanswered_question_publishes_nothing(run):
    def down(*args):
        raise subprocess.CalledProcessError(1, "gh")

    with pytest.raises(subprocess.CalledProcessError):
        run("publish", down)
