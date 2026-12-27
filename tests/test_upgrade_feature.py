"""Test upgrade feature."""

import pytest

from pipcompilemulti.features import FEATURES
from pipcompilemulti.options import OPTIONS


def test_upgrade_package_disables_upgrade():
    """Even if --update is passed, --upgrade-package disables it."""
    OPTIONS.update(
        {
            "upgrade": True,
            "upgrade_packages": ["a"],
        }
    )
    assert not FEATURES.upgrade_all.enabled


@pytest.mark.parametrize("spec", ["pins", "pins[gcs]<1"])
def test_upgrade_package_with_locked_extras(tmp_path, spec):
    """Match the distribution name without changing the spec sent to the resolver."""
    OPTIONS["upgrade_packages"] = [spec]
    (tmp_path / "base.txt").write_text("Pins[gcs,sql]==0.8.3\n", encoding="utf-8")
    (tmp_path / "other.txt").write_text(
        'other[pins]==1.0\npins[gcs] ; python_version == "3.10"\n', encoding="utf-8"
    )

    upgrade = FEATURES.upgrade_selected
    assert upgrade.affected(str(tmp_path / "base.in"))
    assert not upgrade.affected(str(tmp_path / "other.in"))
    assert upgrade.pin_options() == [f"--upgrade-package={spec}"]
