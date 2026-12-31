"""Tests for pip-compile-multi"""

import os
from pathlib import Path

import pytest

from pipcompilemulti.deduplicate import IgnoredPackages, PackageDeduplicator, ResolutionConflict
from pipcompilemulti.dependency import Dependency
from pipcompilemulti.environment import Environment
from pipcompilemulti.features import FEATURES
from pipcompilemulti.features.header import DEFAULT_HEADER
from pipcompilemulti.options import OPTIONS
from pipcompilemulti.utils import reference_cluster

PIN = "pycodestyle==2.3.1        # via flake8"
CMPT = "pycodestyle~=2.3.1        # via flake8"


@pytest.mark.parametrize("spec", ["pins", "pins[gcs]<1"])
def test_selective_compilation_with_extras(tmp_path: Path, spec: str) -> None:
    """Match distribution names in hashed pins, ignoring extras and marker comparisons."""
    OPTIONS["upgrade_packages"] = [spec]
    (tmp_path / "base.txt").write_text(
        'Pins[gcs,sql]==0.8.3; python_version == "3.10" \\\n    --hash=abc\n',
        encoding="utf-8",
    )
    (tmp_path / "other.txt").write_text(
        'other[pins]==1.0\npins[gcs] ; python_version == "3.10"\n# pins==1\n',
        encoding="utf-8",
    )
    assert Environment(str(tmp_path / "base.in")).needs_compilation()
    assert not Environment(str(tmp_path / "other.in")).needs_compilation()


@pytest.mark.parametrize(
    "pin", ["pins[]==1", "pins[ gcs ]==1", "pins== 1.0", "pins~=1.0", "pins[gcs]~=1.0"]
)
def test_selective_compilation_with_alternate_pin_syntax(tmp_path: Path, pin: str) -> None:
    """Recognize compatible releases, empty extras and optional whitespace."""
    OPTIONS["upgrade_packages"] = ["pins"]
    (tmp_path / "base.txt").write_text(pin + "\n", encoding="utf-8")
    assert Environment(str(tmp_path / "base.in")).needs_compilation()


def test_skipped_lockfile_uses_current_compatible_patterns(tmp_path: Path) -> None:
    """Removing --compatible restores exact pins even when the resolver is skipped."""
    lockfile = tmp_path / "base.txt"
    lockfile.write_text("pins[gcs]~=1.2.3\n", encoding="utf-8")
    OPTIONS["upgrade_packages"] = ["other"]
    env = Environment(str(tmp_path / "base.in"))
    assert not env.maybe_create_lockfile()
    assert lockfile.read_text(encoding="utf-8") == "pins[gcs]==1.2.3\n"


def test_compilation_without_lockfile_lookup(tmp_path: Path) -> None:
    """Normal compilation and the autoresolve sink need no existing lockfile."""
    env = Environment(str(tmp_path / "base.in"))
    assert env.needs_compilation()

    OPTIONS.update(upgrade_packages=["pins"], autoresolve=True)
    try:
        FEATURES.on_discover([{"in_path": env.in_path, "refs": []}])
        assert env.needs_compilation()
    finally:
        FEATURES.on_discover([])


def child_environment(parent_pin: str) -> Environment:
    """Create an environment that inherits a single pin from its parent."""
    dedup = PackageDeduplicator()
    dedup.on_discover([{"in_path": "dev", "refs": ["base"]}, {"in_path": "base", "refs": []}])
    base = Environment("base", dedup)
    base.fix_pin(parent_pin)
    dedup.register_packages_for_env("base", base.packages)
    return Environment("dev", dedup)


@pytest.mark.parametrize(
    "parent, child, expected",
    [
        (PIN, PIN, None),
        ("My..Pkg[gcs]==1", "my-pkg[gcs]==1", None),
        ("My..Pkg[gcs]==1", "my-pkg[sql]==1", "my-pkg[sql]==1"),
        ("pins==1", "pins[gcs]==1", "pins[gcs]==1"),
        ("pins @ https://example.org/pins.zip", "pins @ https://example.org/pins.zip", None),
        (
            "git+https://example.org/pins#egg=pins",
            "git+https://example.org/pins#egg=pins[gcs]",
            "git+https://example.org/pins#egg=pins[gcs]",
        ),
        ("pins[gcs]==1", "pins[gcs]==1", None),
        ("pins[gcs]==1", "pins==1", "pins==1"),
        ("pins[gcs]==1", "pins[sql]==1", "pins[sql]==1"),
    ],
)
def test_deduplication(parent: str, child: str, expected: str | None) -> None:
    """Deduplicate by the full package name, including extras."""
    assert child_environment(parent).fix_pin(child) == expected


@pytest.mark.parametrize(
    "parent, child",
    [
        ("x==1", "x==2"),
        ("pins==1", "pins[gcs]==2"),
        ("pins[sql]==2", "pins==1"),
        ("My_Pkg[gcs]==1", "my-pkg[sql]==2"),
    ],
)
def test_fix_pin_detects_version_conflict(parent: str, child: str) -> None:
    """Require the same version even when the requested extras differ."""
    env = child_environment(parent)
    with pytest.raises(ResolutionConflict, match="Please add constraints"):
        env.fix_pin(child)


@pytest.mark.parametrize(
    "parent, child",
    [
        ("pins[gcs]==1", "pins[gcs] @ https://example.org/custom.zip"),
        ("pins @ https://example.org/custom.zip", "pins==1"),
        ("pins @ https://example.org/a.zip", "pins[sql] @ https://example.org/b.zip"),
        ("pins==1", "pins @ https://example.org/custom.zip  --hash=sha256:abc"),
        ("git+https://example.org/pins@v1#egg=pins", "git+https://example.org/pins@v2#egg=pins"),
    ],
)
def test_conflicting_sources(parent: str, child: str) -> None:
    """A direct reference must never silently replace another source."""
    with pytest.raises(ResolutionConflict, match="pins.*conflicting sources"):
        child_environment(parent).fix_pin(child)


def test_parent_resolutions_must_agree() -> None:
    """Conflicting pins in sibling files are detected even without a local pin."""
    with pytest.raises(ResolutionConflict) as exc:
        IgnoredPackages(
            {"pins": "1", "other": "@https://example.org/other.zip"},
            {"pins[sql]": "2", "other": "1"},
        )
    assert "pins was resolved to different versions" in str(exc.value)
    assert "other was resolved from conflicting sources" in str(exc.value)
    assert "https://" not in str(exc.value)


@pytest.mark.parametrize(
    "reference",
    ["git+https://site@0.4.1#egg=dep==1.2.3_git&sub=dir", "dep @ https://site.com/path"],
)
def test_fix_pin_removes_constraint_comments(reference: str) -> None:
    """Remove constraint comments from both VCS and direct references."""
    OPTIONS["skip_constraints"] = True
    section = reference + "\n  # via\n  # -c constraint\n  # -r pkg"
    assert Environment("base.in").fix_pin(section) == reference + "\n  # via -r pkg"


@pytest.mark.parametrize(
    "pattern, pin, expected",
    [
        ("pycode*", PIN, CMPT),
        (
            "pins",
            'pins[gcs,sql]==0.8.3 ; python_version == "3.10"  --hash=abc',
            'pins[gcs,sql]~=0.8.3 ; python_version == "3.10" \\\n    --hash=abc',
        ),
    ],
)
def test_fix_compatible_pin(pattern: str, pin: str, expected: str) -> None:
    """Apply compatibility patterns to the distribution name."""
    OPTIONS["compatible_patterns"] = [pattern]
    assert Environment("base.in").fix_pin(pin) == expected


def test_no_fix_incompatible_pin() -> None:
    """Test dependency is left unchanged be default"""
    env = Environment("")
    result = env.fix_pin(PIN)
    assert result == PIN


@pytest.mark.parametrize(
    "in_path, refs",
    [
        ("base.in", set()),
        ("test.in", {"base.in"}),
        ("local.in", {"test.in"}),
    ],
)
def test_parse_references(in_path: str, refs: set[str]) -> None:
    """Check references are parsed for sample files"""
    env = Environment("")
    result = env.parse_references(os.path.join("requirements", in_path))
    assert result == refs


def test_split_header() -> None:
    """Check that default header is parsed from autogenerated base.txt"""
    with open(os.path.join("requirements", "base.txt"), encoding="utf-8") as fp:
        header, _ = Environment.split_header(fp)
    expected = [line + "\n" for line in DEFAULT_HEADER.splitlines()]
    assert header[1:] == expected


def test_concatenation() -> None:
    """Check lines are joined and extra spaces removed"""
    lines = Environment.concatenated(
        [
            "abc  \\\n",
            "   123  \\\n",
            "?\n",
            "MMM\n",
        ]
    )
    assert list(lines) == ["abc    123 ?", "MMM"]


def test_reference_cluster() -> None:
    """Check cluster propagets both ways"""
    for entry in ["base", "test", "local", "doc"]:
        cluster = reference_cluster(
            [
                {"in_path": "base", "refs": []},
                {"in_path": "test", "refs": ["base"]},
                {"in_path": "local", "refs": ["test"]},
                {"in_path": "doc", "refs": ["base"]},
                {"in_path": "side", "refs": []},
            ],
            entry,
        )
        assert cluster == {"base", "doc", "local", "test"}


def test_parse_vcs_dependencies() -> None:
    """
    Check VCS support
    https://pip.pypa.io/en/stable/reference/pip_install/#vcs-support
    """
    cases = (
        "git://git.myproject.org/MyProject#egg=MyProject",
        "-e git://git.myproject.org/MyProject#egg=MyProject",
        "git+http://git.myproject.org/MyProject#egg=MyProject",
        "-e git+http://git.myproject.org/MyProject#egg=MyProject",
        "git+https://git.myproject.org/MyProject#egg=MyProject",
        "-e git+https://git.myproject.org/MyProject#egg=MyProject",
        "git+ssh://git.myproject.org/MyProject#egg=MyProject",
        "-e git+ssh://git.myproject.org/MyProject#egg=MyProject",
        "git+git://git.myproject.org/MyProject#egg=MyProject",
        "-e git+git://git.myproject.org/MyProject#egg=MyProject",
        "git+file://git.myproject.org/MyProject#egg=MyProject",
        "-e git+file://git.myproject.org/MyProject#egg=MyProject",
        "-e git+git@git.myproject.org:MyProject#egg=MyProject",
        # Passing branch names, a commit hash or a tag name is possible like so:
        "git://git.myproject.org/MyProject.git@master#egg=MyProject",
        "-e git://git.myproject.org/MyProject.git@master#egg=MyProject",
        "git://git.myproject.org/MyProject.git@v1.0#egg=MyProject",
        "-e git://git.myproject.org/MyProject.git@v1.0#egg=MyProject",
        "git://git.myproject.org/MyProject.git@"
        "da39a3ee5e6b4b0d3255bfef95601890afd80709#egg=MyProject",
        "-e git://git.myproject.org/MyProject.git@"
        "da39a3ee5e6b4b0d3255bfef95601890afd80709#egg=MyProject",
        # Mercurial
        "hg+http://hg.myproject.org/MyProject#egg=MyProject",
        "-e hg+http://hg.myproject.org/MyProject#egg=MyProject",
        "hg+https://hg.myproject.org/MyProject#egg=MyProject",
        "-e hg+https://hg.myproject.org/MyProject#egg=MyProject",
        "hg+ssh://hg.myproject.org/MyProject#egg=MyProject",
        "-e hg+ssh://hg.myproject.org/MyProject#egg=MyProject",
        # You can also specify a revision number, a revision hash,
        # a tag name or a local branch name like so:
        "hg+http://hg.myproject.org/MyProject@da39a3ee5e6b#egg=MyProject",
        "-e hg+http://hg.myproject.org/MyProject@da39a3ee5e6b#egg=MyProject",
        "hg+http://hg.myproject.org/MyProject@2019#egg=MyProject",
        "-e hg+http://hg.myproject.org/MyProject@2019#egg=MyProject",
        "hg+http://hg.myproject.org/MyProject@v1.0#egg=MyProject",
        "-e hg+http://hg.myproject.org/MyProject@v1.0#egg=MyProject",
        "hg+http://hg.myproject.org/MyProject@special_feature#egg=MyProject",
        "-e hg+http://hg.myproject.org/MyProject@special_feature#egg=MyProject",
        # Subversion
        "svn+svn://svn.myproject.org/svn/MyProject#egg=MyProject",
        "-e svn+svn://svn.myproject.org/svn/MyProject#egg=MyProject",
        "svn+http://svn.myproject.org/svn/MyProject/trunk@2019#egg=MyProject",
        "-e svn+http://svn.myproject.org/svn/MyProject/trunk@2019#egg=MyProject",
        # Bazaar
        "bzr+http://bzr.myproject.org/MyProject/trunk#egg=MyProject",
        "-e bzr+http://bzr.myproject.org/MyProject/trunk#egg=MyProject",
        "bzr+sftp://user@myproject.org/MyProject/trunk#egg=MyProject",
        "-e bzr+sftp://user@myproject.org/MyProject/trunk#egg=MyProject",
        "bzr+ssh://user@myproject.org/MyProject/trunk#egg=MyProject",
        "-e bzr+ssh://user@myproject.org/MyProject/trunk#egg=MyProject",
        "bzr+ftp://user@myproject.org/MyProject/trunk#egg=MyProject",
        "-e bzr+ftp://user@myproject.org/MyProject/trunk#egg=MyProject",
        "bzr+lp:MyProject#egg=MyProject",
        "-e bzr+lp:MyProject#egg=MyProject",
        # Tags or revisions can be installed like so:
        "bzr+https://bzr.myproject.org/MyProject/trunk@2019#egg=MyProject",
        "-e bzr+https://bzr.myproject.org/MyProject/trunk@2019#egg=MyProject",
        "bzr+http://bzr.myproject.org/MyProject/trunk@v1.0#egg=MyProject",
        "-e bzr+http://bzr.myproject.org/MyProject/trunk@v1.0#egg=MyProject",
        # Zulip
        "-e git+https://github.com/zulip/talon.git@"
        "7d8bdc4dbcfcc5a73298747293b99fe53da55315#egg=talon==1.2.10.zulip1",
        "-e git+https://github.com/zulip/ultrajson@70ac02bec#egg=ujson==1.35+git",
        "-e git+https://github.com/zulip/virtualenv-clone.git@"
        "44e831da39ffb6b9bb5c7d103d98babccdca0456#egg=virtualenv-clone==0.2.6.zulip1",
        '-e "git+https://github.com/zulip/python-zulip-api.git@'
        '0.4.1#egg=zulip==0.4.1_git&subdirectory=zulip"',
        '-e "git+https://github.com/zulip/python-zulip-api.git@'
        '0.4.1#egg=zulip_bots==0.4.1+git&subdirectory=zulip_bots"',
        # AWX:
        "-e git+https://github.com/ansible/ansiconv.git@tower_1.0.0#egg=ansiconv",
        "-e git+https://github.com/ansible/django-qsstats-magic.git@"
        "tower_0.7.2#egg=django-qsstats-magic",
        "-e git+https://github.com/ansible/dm.xmlsec.binding.git@master#egg=dm.xmlsec.binding",
        "-e git+https://github.com/ansible/django-jsonbfield@"
        "fix-sqlite_serialization#egg=jsonbfield",
        "-e git+https://github.com/ansible/docutils.git@master#egg=docutils",
    )
    for line in cases:
        dependency = Dependency(line)
        assert dependency.valid, line
        serialized = dependency.serialize()
        if line.startswith("-e") and "git+git@" not in line:
            expect = line.split(" ", 1)[1]
        else:
            expect = line
        assert serialized == expect


def test_merge_inherited_packages() -> None:
    """Overlapping parent environments contribute each pin once."""
    inherited = IgnoredPackages({"x": "1", "y": "2"}, {"y": "2", "z": "3"})
    assert [inherited[name] for name in ("x", "y", "z")] == ["1", "2", "3"]
