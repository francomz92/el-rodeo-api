from abc import ABC, abstractmethod


class IEmailClient(ABC):
    """Abstracción a nivel de transporte para entregar un mensaje de correo electrónico."""

    @abstractmethod
    def send_email(self, to: list[str], subject: str, body: str) -> None:
        raise NotImplementedError
