"""
Disable upgrades
================

When new dependencies are added it's tempting to keep everything else the same.
To recompile ``.txt`` keeping satisfying version use ``--no-upgrade``:

.. code-block:: text

    --upgrade / --no-upgrade    Upgrade package version (default true)

The option has no effect if there are no existing ``.txt`` files.

When using the ``requirements`` command, disabling upgrades means running ``requirements lock``.
Upgrades are enabled when running ``requirements upgrade``.

Upgrade only selected packages
==============================

To upgrade only one package and keep everything else untouched,
use following option:

.. code-block:: text

    -P, --upgrade-package TEXT  Only upgrade named package.
                                Can be supplied multiple times.

When using the ``requirements`` command, to upgrade only selected packages
pass the list of packages to ``requirements upgrade`` command::

    requirements upgrade Django cryptography

Under the hood it uses `the same option of pip-compile`_
and runs compilation only for files that have one of the passed packages.

Matching uses the distribution name, so ``-P pins`` also upgrades
``pins[gcs]``. Extras and version bounds in the upgrade request are passed
through to the resolver.

This option implies ``--no-upgrade`` and takes precedence over ``--upgrade``.

Thanks to `Jonathan Rogers <https://github.com/JonathanRRogers>`_.

.. _`the same option of pip-compile`: \
        https://github.com/jazzband/pip-tools#updating-requirements
"""

from .base import BaseFeature, ClickOption
from .forward import ForwardOption


class UpgradeAll(ForwardOption):
    """Upgrade all packages in all environments."""

    OPTION_NAME = "upgrade"
    CLICK_OPTION = ClickOption(
        long_option="--upgrade/--no-upgrade",
        default=True,
        is_flag=True,
        help_text="Upgrade package version (default true)",
    )
    enabled_pin_options = ["--upgrade"]


class UpgradeSelected(BaseFeature[list[str] | tuple[str, ...] | None]):
    """Upgrade only specific packages in all environments."""

    OPTION_NAME = "upgrade_packages"
    CLICK_OPTION = ClickOption(
        long_option="--upgrade-package",
        short_option="-P",
        multiple=True,
        help_text="Only upgrade named package. Can be supplied multiple times.",
    )

    @property
    def package_specs(self) -> list[str] | tuple[str, ...]:
        """List of package specs to upgrade."""
        return self.value or []

    def pin_options(self) -> list[str]:
        """Pin command options for upgrading specific packages."""
        return ["--upgrade-package=" + package for package in self.package_specs]
