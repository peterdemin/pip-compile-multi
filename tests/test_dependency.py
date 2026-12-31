"""Dependency parser tests."""

import pytest

from pipcompilemulti.dependency import Dependency
from pipcompilemulti.options import OPTIONS

# Include every field in comparisons, even when a requirement omits it.
DEFAULTS = {
    "valid": True,
    "is_vcs": False,
    "is_at": False,
    "extras": "",
    "version": "",
    "source": "",
    "markers": "",
    "hashes": "",
    "comment": "",
}

VIA_COMMENT = "\n  # via\n  # -c constraint\n  # -r pkg"


@pytest.mark.parametrize(
    "line, expected, serialized",
    [
        pytest.param(
            "pins[gcs]~=1.2.3",
            {
                "package": "pins",
                "extras": "[gcs]",
                "version": "1.2.3",
                "comment_span": (16, 16),
            },
            "pins[gcs]==1.2.3",
            id="compatible-release",
        ),
        pytest.param(
            "pins[gcs] @ https://example.org/pins.zip  --hash=sha256:abc",
            {
                "package": "pins",
                "is_at": True,
                "source": "https://example.org/pins.zip",
                "extras": "[gcs]",
                "hashes": "--hash=sha256:abc",
                "comment_span": (59, 59),
            },
            "pins[gcs] @ https://example.org/pins.zip \\\n    --hash=sha256:abc",
            id="hashed-direct-url",
        ),
        pytest.param(
            "six==1.0    # via pkg",
            {
                "package": "six",
                "version": "1.0",
                "comment": "    # via pkg",
                "comment_span": (8, 21),
            },
            "six==1.0                  # via pkg",
            id="inline-comment",
        ),
        pytest.param(
            "https://site.com/path#egg=dep" + VIA_COMMENT,
            {
                "source": "https://site.com/path#egg=dep",
                "package": "dep",
                "is_vcs": True,
                "comment": VIA_COMMENT,
                "comment_span": (29, 66),
            },
            None,
            id="egg-reference",
        ),
        pytest.param(
            "git+https://site@0.4.1#egg=dep==1.2.3_git&sub=dir" + VIA_COMMENT,
            {
                "source": "git+https://site@0.4.1#egg=dep==1.2.3_git&sub=dir",
                "package": "dep",
                "is_vcs": True,
                "comment": VIA_COMMENT,
                "comment_span": (49, 86),
            },
            None,
            id="versioned-egg-reference",
        ),
        pytest.param(
            "dep @ https://site.com/path" + VIA_COMMENT,
            {
                "source": "https://site.com/path",
                "package": "dep",
                "is_at": True,
                "comment": VIA_COMMENT,
                "comment_span": (27, 64),
            },
            None,
            id="direct-url",
        ),
        pytest.param(
            "gcsfs==2022.02.1    # via pkg",
            {
                "package": "gcsfs",
                "version": "2022.2.1",
                "comment": "    # via pkg",
                "comment_span": (16, 29),
            },
            "gcsfs==2022.2.1           # via pkg",
            id="leading-zeros",
        ),
        pytest.param(
            'dep==1 ; sys_platform == "darwin" # Comment',
            {
                "package": "dep",
                "version": "1",
                "markers": ' ; sys_platform == "darwin"',
                "comment": " # Comment",
                "comment_span": (33, 43),
            },
            'dep==1 ; sys_platform == "darwin"  # Comment',
            id="platform-marker",
        ),
        pytest.param(
            'pins==1;python_version=="3.12"',
            {
                "package": "pins",
                "version": "1",
                "markers": ';python_version=="3.12"',
                "comment_span": (30, 30),
            },
            None,
            id="compact-marker",
        ),
        pytest.param(
            "lib==ver  --hash=123 --hash=abc",
            {
                "package": "lib",
                "version": "ver",
                "hashes": "--hash=123 --hash=abc",
                "comment_span": (31, 31),
            },
            "lib==ver \\\n    --hash=123 \\\n    --hash=abc",
            id="multiple-hashes",
        ),
        pytest.param(
            "lib==ver  --hash=123 --hash=abc    # comment",
            {
                "package": "lib",
                "version": "ver",
                "hashes": "--hash=123 --hash=abc",
                "comment": "    # comment",
                "comment_span": (31, 44),
            },
            "lib==ver \\\n    --hash=123 \\\n    --hash=abc    # comment",
            id="hashes-with-comment",
        ),
        pytest.param(
            "pins[]==1",
            {
                "package": "pins",
                "extras": "[]",
                "version": "1",
                "comment_span": (9, 9),
            },
            None,
            id="empty-extras",
        ),
        pytest.param(
            "pins[ gcs , sql ]==1",
            {
                "package": "pins",
                "extras": "[ gcs , sql ]",
                "version": "1",
                "comment_span": (20, 20),
            },
            None,
            id="spaced-extras",
        ),
        pytest.param(
            "pins== 1.0",
            {
                "package": "pins",
                "version": "1.0",
                "comment_span": (10, 10),
            },
            "pins==1.0",
            id="space-after-pin",
        ),
        pytest.param(
            "git+https://example.org/pins#egg=pins[gcs]&subdirectory=src",
            {
                "source": "git+https://example.org/pins#egg=pins&subdirectory=src",
                "package": "pins",
                "is_vcs": True,
                "extras": "[gcs]",
                "comment_span": (59, 59),
            },
            None,
            id="vcs-with-extras",
        ),
        pytest.param(
            "pins[gcs,sql]==0.8.3",
            {
                "package": "pins",
                "extras": "[gcs,sql]",
                "version": "0.8.3",
                "comment_span": (20, 20),
            },
            None,
            id="multiple-extras",
        ),
        pytest.param(
            "pins[gcs] @ https://example.org/pins.zip",
            {
                "source": "https://example.org/pins.zip",
                "package": "pins",
                "extras": "[gcs]",
                "is_at": True,
                "comment_span": (40, 40),
            },
            None,
            id="direct-url-with-extras",
        ),
    ],
)
def test_dependency(line: str, expected: dict[str, object], serialized: str | None) -> None:
    """Check every parsed field and expect unchanged output unless specified."""
    OPTIONS["skip_constraints"] = False
    dependency = Dependency(line)
    assert vars(dependency) == {**DEFAULTS, "line": line, **expected}
    assert dependency.serialize() == (serialized if serialized is not None else line)


def test_serialize_preserves_parsed_fields() -> None:
    """Changing the operator and comments preserves the full post-release version."""
    line = "pins[gcs]==1.2.3.post4" + VIA_COMMENT
    dependency = Dependency(line)
    parsed = vars(dependency).copy()
    OPTIONS.update(compatible_patterns=["pins"], skip_constraints=True)
    assert dependency.serialize() == "pins[gcs]~=1.2.3.post4\n  # via -r pkg"
    assert vars(dependency) == parsed

    OPTIONS.update(compatible_patterns=[], skip_constraints=False)
    assert dependency.serialize() == line
