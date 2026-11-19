"""Unit tests for the generic email notification handler."""

from src.common.domain.events.base import DomainEvent
from src.common.infrastructure.events.handlers.email_notification import (
    EmailNotificationHandler,
)


class RecordingNotifier:
    """Fake IEmailNotifier that records send calls."""

    def __init__(self):
        self.calls = []

    def send(self, to, subject, body):
        self.calls.append((to, subject, body))


def _event(emails):
    return DomainEvent(
        event_type="user.registered",
        metadata={"emails": emails, "title": "Hola", "body": "Cuerpo"},
    )


def test_send_uses_email_list_directly():
    notifier = RecordingNotifier()
    EmailNotificationHandler(notifier)(_event(["a@rodeo.com", "b@rodeo.com"]))
    to, subject, body = notifier.calls[0]
    assert to == ["a@rodeo.com", "b@rodeo.com"]
    assert subject == "Hola"
    assert body == "Cuerpo"


def test_send_wraps_single_string_email():
    notifier = RecordingNotifier()
    EmailNotificationHandler(notifier)(_event("a@rodeo.com"))
    assert notifier.calls[0][0] == ["a@rodeo.com"]
