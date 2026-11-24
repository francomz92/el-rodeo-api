"""Tests for Celery task autodiscovery.

Verifies that the billing task modules referenced in
``src.common.infrastructure.workers.app`` actually exist and can be
imported by the Celery autodiscovery mechanism.
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

APP_PATH = Path("src/common/infrastructure/workers/app.py")


class TestCeleryTaskDiscovery:
    """Billing task modules referenced by autodiscover_tasks() exist.

    The old ``_billing_tasks`` module was split into ``_expire_trials_task``
    and ``_monthly_billing_task``.  The autodiscovery call in ``app.py``
    MUST reference the real split modules, not the old monolithic one.
    """

    def _get_autodiscover_packages(self) -> list[str]:
        """Parse packages list from app.py's autodiscover_tasks() call."""
        src = APP_PATH.read_text()
        # Find the packages list after autodiscover_tasks
        start = src.find("autodiscover_tasks")
        assert start != -1, "autodiscover_tasks() call not found in app.py"

        # Extract the list literal after "packages=["
        bracket_start = src.find("[", start)
        bracket_end = src.find("]", bracket_start)
        list_content = src[bracket_start + 1 : bracket_end]

        packages = []
        for line in list_content.split(","):
            line = line.strip().strip('"').strip("'")
            if line:
                packages.append(line)
        return packages

    def test_autodiscovery_packages_are_importable(self) -> None:
        """Every package in app.py's autodiscover_tasks() call is importable.

        This catches dangling references like the old _billing_tasks module.
        """
        packages = self._get_autodiscover_packages()
        assert packages, "autodiscover_tasks packages list is empty"

        failed = []
        for pkg in packages:
            try:
                import_module(pkg)
            except ModuleNotFoundError:
                failed.append(pkg)

        assert not failed, f"autodiscover_tasks references non-existent module(s): {failed}"

    def test_expire_trials_task_module_has_task(self) -> None:
        """_expire_trials_task module is importable and has the task."""
        mod = import_module("src.billing.infrastructure.workers._expire_trials_task")
        assert hasattr(mod, "expire_trials_task")

    def test_monthly_billing_task_module_has_task(self) -> None:
        """_monthly_billing_task module is importable and has the task."""
        mod = import_module("src.billing.infrastructure.workers._monthly_billing_task")
        assert hasattr(mod, "monthly_billing_task")

    def test_reconcile_expired_subscriptions_task_module_has_task(self) -> None:
        """_reconcile_expired_subscriptions_task module is importable and has the task."""
        mod = import_module("src.billing.infrastructure.workers._reconcile_expired_subscriptions_task")
        assert hasattr(mod, "reconcile_expired_subscriptions_task")
