"""Test upgrade feature."""

from pipcompilemulti.features.controller import FeaturesController
from pipcompilemulti.options import OPTIONS


def test_upgrade_package_disables_upgrade() -> None:
    """Forward the original spec and suppress the global upgrade flag."""
    OPTIONS.update(upgrade=True, upgrade_packages=["pins[gcs]<1"])
    features = FeaturesController()
    features.on_discover([{"in_path": "base.in", "refs": []}])
    options = features.pin_options("base.in")
    assert "--upgrade" not in options
    assert "--upgrade-package=pins[gcs]<1" in options
