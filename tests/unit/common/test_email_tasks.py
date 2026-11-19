"""Unit tests for the Celery send_email task body.

The retry policy (autoretry_for, max_retries, backoff) is already pinned by
the billing dunning suite; here we pin the wrapper contract: the task builds
an EmailService backed by the SMTP client and delegates the send.
No broker and no real SMTP connection are involved.
"""

from unittest.mock import patch

from src.common.infrastructure.workers.email_tasks import send_email


def test_send_email_delegates_to_email_service_with_smtp_client():
    with (
        patch("src.common.infrastructure.workers.email_tasks.EmailService") as service_cls,
        patch("src.common.infrastructure.workers.email_tasks.SMTPClient") as client_cls,
    ):
        send_email.run(to=["a@rodeo.com"], subject="Hola", body="Cuerpo")

    client_cls.assert_called_once_with()
    service_cls.assert_called_once_with(client=client_cls.return_value)
    service_cls.return_value.send_email.assert_called_once_with(
        ["a@rodeo.com"], "Hola", "Cuerpo"
    )
