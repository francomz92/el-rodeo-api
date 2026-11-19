"""Unit tests for the Celery outbox_forwarder_task.

The task owns its orchestration inline (unlike the billing tasks, it does not
delegate to a case), so the tests patch the seams it touches — UnitOfWork,
OutboxRepository and WebhookDispatcher — and pin its contract:

- Queries PENDING events in bounded batches (OUTBOX_BATCH_LIMIT)
- Matches active subscriptions by event type and delivers signed payloads
- Marks events SENT when nobody is subscribed or all deliveries succeed
- Increments retry_count and counts the event as failed on failed delivery
- Deactivates a subscription after 5 cumulative failures
- Marks an event permanently FAILED after MAX_OUTBOX_RETRIES
- Never raises: unexpected errors roll back and return a zero summary

No broker and no database are involved: task.run() executes synchronously.
"""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from src.common.infrastructure.persistence.models.event_outbox import EventOutbox
from src.common.infrastructure.persistence.models.webhook_subscription import (
    WebhookSubscription,
)
from src.common.infrastructure.workers.event_tasks import (
    MAX_OUTBOX_RETRIES,
    OUTBOX_BATCH_LIMIT,
    outbox_forwarder_task,
)

EVENTS_MODULE = "src.common.infrastructure.workers.event_tasks"


class _FakeUoW:
    """Minimal async UnitOfWork double: exposes db and the webhook repo."""

    def __init__(self, webhook_repo):
        self.db = MagicMock()
        self._webhook_repo = webhook_repo
        self.commits = 0
        self.rollbacks = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    def get_repository(self, port):
        return self._webhook_repo

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _outbox_event(event_type="payment.received", retry_count=0):
    return EventOutbox(
        id=uuid4(),
        event_id=uuid4(),
        aggregate_id=uuid4(),
        event_type=event_type,
        payload={"amount": 100},
        retry_count=retry_count,
    )


def _subscription(event_types, failure_count=0):
    return WebhookSubscription(
        id=uuid4(),
        url="https://example.com/hook",
        secret="raw-secret",
        subscribed_events=list(event_types),
        failure_count=failure_count,
        is_active=True,
    )


def _run_task(
    *,
    pending,
    subscriptions,
    dispatch_result=True,
    get_pending_error=None,
):
    """Run the task against fakes; return (summary, outbox, webhook, dispatcher, uow)."""
    outbox_repo = MagicMock()
    outbox_repo.get_pending = AsyncMock(return_value=pending)
    if get_pending_error is not None:
        outbox_repo.get_pending = AsyncMock(side_effect=get_pending_error)
    outbox_repo.mark_sent = AsyncMock()
    outbox_repo.mark_failed = AsyncMock()

    webhook_repo = MagicMock()
    webhook_repo.list_all_active = AsyncMock(return_value=subscriptions)
    webhook_repo.update = AsyncMock()

    dispatcher = MagicMock()
    dispatcher.dispatch = AsyncMock(return_value=dispatch_result)

    uow = _FakeUoW(webhook_repo)

    with (
        patch(f"{EVENTS_MODULE}.UnitOfWork", lambda **kwargs: uow),
        patch(f"{EVENTS_MODULE}.OutboxRepository", lambda db: outbox_repo),
        patch(f"{EVENTS_MODULE}.WebhookDispatcher", lambda: dispatcher),
    ):
        summary = outbox_forwarder_task.run()

    return summary, outbox_repo, webhook_repo, dispatcher, uow


class TestOutboxForwarderTask:
    """outbox_forwarder_task delivers pending outbox events to subscribers."""

    def test_no_pending_events_returns_zero_summary(self):
        summary, outbox_repo, _, _, uow = _run_task(pending=[], subscriptions=[])

        assert summary == {"processed": 0, "succeeded": 0, "failed": 0}
        outbox_repo.get_pending.assert_awaited_once_with(OUTBOX_BATCH_LIMIT)
        outbox_repo.mark_sent.assert_not_called()
        assert uow.commits == 0

    def test_no_active_subscriptions_marks_all_sent(self):
        events = [_outbox_event(), _outbox_event("payment.failed")]
        summary, outbox_repo, _, dispatcher, _ = _run_task(
            pending=events,
            subscriptions=[],
        )

        assert summary == {"processed": 2, "succeeded": 2, "failed": 0}
        assert outbox_repo.mark_sent.await_count == 2
        dispatcher.dispatch.assert_not_called()

    def test_delivers_signed_payload_to_matching_subscribers(self):
        event = _outbox_event("payment.received")
        sub = _subscription(["payment.received"])
        summary, outbox_repo, _, dispatcher, _ = _run_task(
            pending=[event],
            subscriptions=[sub],
        )

        dispatcher.dispatch.assert_awaited_once_with(
            url="https://example.com/hook",
            secret="raw-secret",
            payload={"amount": 100},
            event_id=str(event.event_id),
        )
        outbox_repo.mark_sent.assert_awaited_once_with(event)
        assert summary == {"processed": 1, "succeeded": 1, "failed": 0}

    def test_event_without_subscribers_is_marked_sent(self):
        event = _outbox_event("unmatched.type")
        sub = _subscription(["payment.received"])
        summary, outbox_repo, _, dispatcher, _ = _run_task(
            pending=[event],
            subscriptions=[sub],
        )

        dispatcher.dispatch.assert_not_called()
        outbox_repo.mark_sent.assert_awaited_once_with(event)
        assert summary["succeeded"] == 1

    def test_failed_delivery_increments_retry_and_fails_sub(self):
        event = _outbox_event("payment.received")
        sub = _subscription(["payment.received"])
        summary, outbox_repo, webhook_repo, _, _ = _run_task(
            pending=[event],
            subscriptions=[sub],
            dispatch_result=False,
        )

        assert summary["failed"] == 1
        assert event.retry_count == 1
        outbox_repo.mark_sent.assert_not_called()
        webhook_repo.update.assert_awaited_once_with(
            id=sub.id,
            failure_count=1,
            is_active=None,
        )

    def test_subscription_deactivated_after_five_cumulative_failures(self):
        event = _outbox_event("payment.received")
        sub = _subscription(["payment.received"], failure_count=4)
        _, _, webhook_repo, _, _ = _run_task(
            pending=[event],
            subscriptions=[sub],
            dispatch_result=False,
        )

        assert sub.failure_count == 5
        assert sub.is_active is False
        webhook_repo.update.assert_awaited_once_with(
            id=sub.id,
            failure_count=5,
            is_active=False,
        )

    def test_permanent_failure_marks_event_failed_at_max_retries(self):
        event = _outbox_event("payment.received", retry_count=MAX_OUTBOX_RETRIES - 1)
        sub = _subscription(["payment.received"])
        summary, outbox_repo, _, _, _ = _run_task(
            pending=[event],
            subscriptions=[sub],
            dispatch_result=False,
        )

        assert event.retry_count == MAX_OUTBOX_RETRIES
        outbox_repo.mark_failed.assert_awaited_once_with(event)
        assert summary["failed"] == 1

    def test_unexpected_error_rolls_back_and_returns_zero_summary(self):
        summary, _, _, _, uow = _run_task(
            pending=[],
            subscriptions=[],
            get_pending_error=RuntimeError("boom"),
        )

        assert summary == {"processed": 0, "succeeded": 0, "failed": 0}
        assert uow.rollbacks == 1
