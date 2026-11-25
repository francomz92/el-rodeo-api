"""Tests for reconcile_expired_subscriptions_task and its beat entry (T3 — S5).

Same layout as the trial-expiry task tests: the task is a thin wrapper, so its
case class is patched and the wrapper contract is asserted. The beat entry is
checked against the real registration function so a missing or colliding
schedule fails here.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from celery import Celery

from src.common.infrastructure.workers.cron_tasks_register import register_cron_tasks

MODULE = "src.billing.infrastructure.workers._reconcile_expired_subscriptions_task"
BEAT_ENTRY = "reconcile_expired_subscriptions"


class TestReconcileExpiredSubscriptionsTask:
    """The Celery wrapper around ReconcileExpiredSubscriptionsBatchCase."""

    @patch("{}.ReconcileExpiredSubscriptionsBatchCase".format(MODULE))
    def test_task_returns_case_summary(self, mock_case_cls: MagicMock) -> None:
        """The task returns exactly what the case returns."""
        from src.billing.infrastructure.workers._reconcile_expired_subscriptions_task import (
            reconcile_expired_subscriptions_task,
        )

        summary = {"processed": 3, "succeeded": 2, "failed": 1, "skipped": 0}
        mock_case_cls.return_value.execute = AsyncMock(return_value=summary)

        result = reconcile_expired_subscriptions_task()

        assert result == summary
        mock_case_cls.assert_called_once()
        mock_case_cls.return_value.execute.assert_awaited_once()

    @patch("{}.ReconcileExpiredSubscriptionsBatchCase".format(MODULE))
    def test_case_failure_returns_zeroes_without_raising(self, mock_case_cls: MagicMock) -> None:
        """An unexpected case error is logged and reported as zeroes."""
        from src.billing.infrastructure.workers._reconcile_expired_subscriptions_task import (
            reconcile_expired_subscriptions_task,
        )

        mock_case_cls.return_value.execute = AsyncMock(side_effect=RuntimeError("boom"))

        result = reconcile_expired_subscriptions_task()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}


class TestReconcileExpiredSubscriptionsBeatRegistration:
    """S5: own beat entry, scheduled away from the other billing tasks."""

    def _beat_schedule(self) -> dict:
        app = Celery()
        register_cron_tasks(app)
        return app.conf.beat_schedule

    def test_has_its_own_entry_pointing_at_the_task(self) -> None:
        entry = self._beat_schedule()[BEAT_ENTRY]

        assert entry["task"] == f"{MODULE}.reconcile_expired_subscriptions_task"

    def test_schedule_does_not_collide_with_trials_or_monthly_billing(self) -> None:
        schedule = self._beat_schedule()
        reconcile_hours = set(schedule[BEAT_ENTRY]["schedule"].hour)

        assert reconcile_hours
        for other in ("expire_trials", "monthly_billing"):
            assert reconcile_hours.isdisjoint(set(schedule[other]["schedule"].hour))
