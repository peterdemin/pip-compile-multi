"""Dependency class"""

import re

from .features import FEATURES

NAME = r"[a-zA-Z0-9_.-]+"
EXTRAS = rf"\[\s*(?:{NAME}\s*(?:,\s*{NAME}\s*)*)?\]"
PACKAGE = rf"(?P<package>{NAME})(?P<extras>{EXTRAS})?"
RE_NAME = re.compile(NAME)


def normalized_name(spec: str) -> str:
    """Extract the normalized distribution name from a package specification."""
    match = RE_NAME.match(spec)
    if match is None:
        raise ValueError(f"{spec!r} does not appear to be a valid package spec")
    return re.sub(r"[-_.]+", "-", match.group()).lower()


class Dependency:  # pylint: disable=too-many-instance-attributes
    r"""Single dependency.

    Comment may span multiple lines.

    >>> print(Dependency(
    ...   "six==1.0\n "
    ...   "    --hash=abcdef\n"
    ...   "    # via\n"
    ...   "    #   app\n"
    ...   "    #   pkg"
    ... ).serialize("base.in"))
    six==1.0 \
        --hash=abcdef
        # via
        #   app
        #   pkg
    >>> print(Dependency(
    ...   "six==1.0\n"
    ...   "    # via\n"
    ...   "    #   app\n"
    ...   "    #   pkg"
    ... ).serialize("base.in"))
    six==1.0
        # via
        #   app
        #   pkg
    >>> # Old-style one-line
    >>> print(Dependency("six==1.0    # via pkg").serialize("base.in"))
    six==1.0                  # via pkg
    >>> print(Dependency("-e https://site#egg=pkg==1\n   # via lib").serialize("base.in"))
    https://site#egg=pkg==1
       # via lib
    >>> print(Dependency('dep==1 ; sys_platform == "darwin"').serialize("base.in"))
    dep==1 ; sys_platform == "darwin"
    """

    COMMENT_JUSTIFICATION = 26

    # Example:
    # unidecode==0.4.21         # via myapp
    # [package]  [version]      [comment]
    RE_DEPENDENCY = re.compile(
        rf"{PACKAGE}[ \t]*==[ \t]*(?P<version>[^\s;]+)"
        r"(?P<markers>\s*;\s*.+?)?"
        r"(?P<hashes>(?:\s*--hash=\S+)+)?"
        r"(?P<comment>(?:\s*#.*)+)?$"
    )
    RE_EDITABLE_FLAG = re.compile(r"^-e ")
    # -e git+https://github.com/ansible/docutils.git@master#egg=docutils
    # -e "git+https://github.com/zulip/python-zulip-api.git@
    #                 0.4.1#egg=zulip==0.4.1_git&subdirectory=zulip"
    RE_VCS_DEPENDENCY = re.compile(
        r"(?iu)(?P<editable>-e)?"
        r"\s*"
        r"(?P<prefix>\S+#egg=)"
        rf"{PACKAGE}"
        r"(?P<postfix>\S*)"
        r"(?P<markers>\s+;\s+.+?)?"
        r"(?P<comment>(?:\s*#.*)+)?$"
    )
    # New format, replacing old VCS dependency:
    # docutils @ git+https://github.com/ansible/docutils.git@master
    RE_AT_DEPENDENCY = re.compile(
        r"(?iu)(?P<editable>-e)?"
        r"\s*"
        rf"{PACKAGE}"
        r" @ "
        r"(?P<url>\S+)"
        r"(?P<markers>\s+;\s+.+?)?"
        r"(?P<comment>(?:\s*#.*)+)?$"
    )
    # Example: 2022.02.1 -> 2022.2.1
    RE_IGNORED_ZEROS = re.compile(r"(?<=\.)0+(?=\d)")

    def __init__(self, line: str) -> None:
        self.line = line
        match = (
            self.RE_VCS_DEPENDENCY.match(line)
            or self.RE_AT_DEPENDENCY.match(line)
            or self.RE_DEPENDENCY.match(line)
        )
        self.valid = match is not None
        self.is_vcs = match is not None and match.re is self.RE_VCS_DEPENDENCY
        self.is_at = match is not None and match.re is self.RE_AT_DEPENDENCY
        if match is None:
            return
        self.package = match["package"]
        self.extras = match["extras"] or ""
        self.markers = match["markers"] or ""
        self.comment = (match["comment"] or "").rstrip()
        self.comment_span = self._adjust_span(match.span("comment"), match)
        if self.is_vcs or self.is_at:
            self.version = ""
            self.hashes = ""
        else:
            self.version = self.RE_IGNORED_ZEROS.sub("", match["version"])
            self.hashes = (match["hashes"] or "").strip()

    @property
    def qualified_name(self) -> str:
        """Package name with the requested extras as written."""
        return self.package + self.extras

    def serialize(self, in_path: str) -> str:
        """Render the dependency for an environment without changing the parsed fields."""
        comment = FEATURES.process_dependency_comments(self.comment)
        if self.is_vcs or self.is_at:
            return self.without_editable(self.line[: self.comment_span[0]]).strip() + comment
        version = FEATURES.drop_post(in_path, self.package, self.version)
        constraint = FEATURES.constraint(self.package)
        package_version = f"{self.qualified_name}{constraint}{version}  "
        if self.markers:
            package_version = f"{package_version.strip()}{self.markers}  "
        if self.hashes:
            lines = [package_version.strip(), *self.hashes.split()]
            return " \\\n    ".join(lines) + comment
        if comment.startswith("\n"):
            return package_version.rstrip() + comment.rstrip()
        return (package_version.ljust(self.COMMENT_JUSTIFICATION) + comment.lstrip()).rstrip()

    @classmethod
    def without_editable(cls, line: str) -> str:
        """
        Remove the editable flag.
        It's there because pip-compile can't yet do without it
        (see https://github.com/jazzband/pip-tools/issues/272 upstream),
        but in the output of pip-compile it's no longer needed.
        """
        if "git+git@" in line:
            # git+git can't be installed without -e:
            return line
        return cls.RE_EDITABLE_FLAG.sub("", line)

    @staticmethod
    def _adjust_span(span: tuple[int, int], matchobj: re.Match[str]) -> tuple[int, int]:
        if span == (-1, -1):
            length = matchobj.span()[1]
            return (length, length)
        return span
