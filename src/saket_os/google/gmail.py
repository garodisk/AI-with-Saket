import base64
from dataclasses import dataclass
from email.message import EmailMessage

from saket_os.google.sign_in import Access
from saket_os.http import Http

SEND = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


@dataclass
class GmailAlerts:
    """Sends to one address, fixed when the program starts."""

    access: Access
    http: Http
    recipient: str

    def send(self, subject: str, body: str) -> None:
        message = EmailMessage()
        message["To"] = self.recipient
        message["Subject"] = subject
        message.set_content(body)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        self.http.send(
            "POST", SEND, repeatable=False, headers=self.access.headers(), json={"raw": raw}
        )
