"""Remove packages included in referenced environments."""

from __future__ import annotations

from collections.abc import Collection, Mapping

from .dependency import normalize, normalized_name
from .types import EnvironmentSpec
from .utils import recursive_refs


class ResolutionConflict(RuntimeError):
    """A distribution has inconsistent versions or sources."""


class PackageDeduplicator:
    """Remove packages included in referenced environments."""

    def __init__(self) -> None:
        self.env_packages: dict[str, Mapping[str, str]] = {}
        self.env_confs: Collection[EnvironmentSpec] | None = None

    def on_discover(self, env_confs: Collection[EnvironmentSpec]) -> None:
        """Save environment references."""
        self.env_confs = env_confs

    def register_packages_for_env(self, in_path: str, packages: Mapping[str, str]) -> None:
        """Save environment packages."""
        self.env_packages[in_path] = packages

    def ignored_packages(self, in_path: str) -> IgnoredPackages:
        """Collect inherited pins and check their versions and sources."""
        refs = sorted(self.recursive_refs(in_path))
        return IgnoredPackages(*(self.env_packages[ref] for ref in refs))

    def recursive_refs(self, in_path: str) -> Collection[str]:
        """Return recursive list of environment names referenced by in_path."""
        if self.env_confs is None:
            return {}
        return recursive_refs(self.env_confs, in_path)


class IgnoredPackages:
    """Check resolutions by distribution and deduplicate by name including extras."""

    def __init__(self, *parents: Mapping[str, str]) -> None:
        self._resolutions: dict[str, str] = {}
        self._inherited: dict[str, str] = {}
        errors: set[str] = set()
        for packages in parents:
            for name, resolution in packages.items():
                try:
                    self.check_resolution(name, resolution)
                except ResolutionConflict as conflict:
                    errors.add(str(conflict))
                self._inherited[normalize(name)] = resolution
        if errors:
            raise ResolutionConflict("\n".join(sorted(errors)))

    def check_resolution(self, package: str, resolution: str) -> None:
        """Record the first resolution and reject any conflicting version or source."""
        name = normalized_name(package)
        previous = self._resolutions.setdefault(name, resolution)
        if previous == resolution:
            return
        if previous.startswith("@") or resolution.startswith("@"):
            # Source URLs may contain credentials.
            raise ResolutionConflict(f"Package {name} was resolved from conflicting sources")
        raise ResolutionConflict(
            f"Package {name} was resolved to different versions: {previous} and {resolution}. "
            "Please add constraints for the package version."
        )

    def __getitem__(self, key: str) -> str:
        return self._inherited[normalize(key)]

    def __contains__(self, key: str) -> bool:
        return normalize(key) in self._inherited
