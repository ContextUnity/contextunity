"""
IMAP Fetcher — download files from email attachments.

Config keys:
    imap_host: str - IMAP server hostname (parsed from URL if not provided)
    imap_port: int - IMAP port (default: 993)
    username_env: str - env var for username (default: IMAP_USERNAME)
    password_env: str - env var for password (default: IMAP_PASSWORD)
    folder: str - mailbox folder (default: INBOX)
    subject_filter: str - filter emails by subject
    sender_filter: str - filter emails by sender
    since_filter: str - filter emails by date (e.g. "01-Jan-2023")
"""

import email as email_lib
import imaplib
import ssl
from email.header import decode_header
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseFetcher
from cu.commerce.harvester.registry import Registry

logger = get_context_unit_logger(__name__)


@Registry.register_fetcher("imap")
class ImapFetcher(BaseFetcher):
    """
    Fetcher that downloads file attachments from emails via IMAP.
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        # Parse connection info from URL or config
        parsed = urlparse(url)
        host = self.config.get("imap_host") or parsed.hostname
        port = self.config.get("imap_port") or parsed.port or 993

        username_env = self.config.get("username_env", "IMAP_USERNAME")
        password_env = self.config.get("password_env", "IMAP_PASSWORD")

        from django.conf import settings

        username = getattr(settings, username_env, "")
        password = getattr(settings, password_env, "")

        if not username or not password:
            raise RuntimeError(f"{username_env} and {password_env} environment variables are required")

        folder = self.config.get("folder", "INBOX")
        subject_filter = self.config.get("subject_filter") or self.config.get("email_subject")
        sender_filter = self.config.get("sender_filter") or self.config.get("email_sender")
        since_filter = self.config.get("since_filter") or self.config.get("email_since")

        logger.info(f"Connecting to IMAP {host}:{port} as {username}...")

        try:
            context = ssl.create_default_context()
            mail = imaplib.IMAP4_SSL(host, port, ssl_context=context)

            try:
                mail.login(username, password)
                logger.debug("IMAP login successful")

                mail._encoding = "utf-8"
                mail.select(folder)

                # Build search criteria (ASCII-safe only for server-side)
                criteria = []
                if sender_filter:
                    criteria.extend(["FROM", sender_filter])
                if since_filter:
                    criteria.extend(["SINCE", since_filter])

                if not criteria:
                    criteria.append("ALL")

                logger.info(f"Searching emails with criteria: {' '.join(criteria)}")
                status, messages = mail.search(None, *criteria)
                if status != "OK":
                    logger.warning(f"IMAP search failed: {status}")
                    return None

                email_ids = messages[0].split()
                if not email_ids:
                    logger.warning("No emails found matching criteria")
                    return None

                # Sort latest first
                email_ids.sort(key=int, reverse=True)

                expected_ext = dest_path.suffix.lower()

                for eid in email_ids:
                    logger.debug(f"Checking email ID: {eid.decode()}")

                    # Fetch headers first
                    status, msg_data = mail.fetch(eid, "(BODY.PEEK[HEADER])")
                    if status != "OK":
                        continue

                    raw_headers = msg_data[0][1]
                    msg = email_lib.message_from_bytes(raw_headers)

                    # Filter by subject
                    if subject_filter:
                        subject_raw, encoding = decode_header(msg.get("Subject", ""))[0]
                        if isinstance(subject_raw, bytes):
                            subject_str = subject_raw.decode(encoding or "utf-8", errors="replace")
                        else:
                            subject_str = subject_raw

                        if subject_filter.lower() not in subject_str.lower():
                            logger.debug(f"Skipping email {eid.decode()}: subject mismatch ('{subject_str}')")
                            continue

                    # Fetch full message for attachment
                    status, msg_full_data = mail.fetch(eid, "(RFC822)")
                    if status != "OK":
                        continue

                    raw_email = msg_full_data[0][1]
                    msg_full = email_lib.message_from_bytes(raw_email)

                    for part in msg_full.walk():
                        if part.get_content_maintype() == "multipart":
                            continue
                        if part.get("Content-Disposition") is None:
                            continue

                        filename = part.get_filename()
                        if filename:
                            decoded_fn = decode_header(filename)[0][0]
                            if isinstance(decoded_fn, bytes):
                                filename = decoded_fn.decode(errors="replace")

                            if expected_ext and not filename.lower().endswith(expected_ext):
                                logger.debug(f"Skipping attachment {filename}: extension mismatch")
                                continue

                            logger.info(f"Found matching attachment: {filename}")

                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            with dest_path.open("wb") as f:
                                f.write(part.get_payload(decode=True))

                            return filename

                return None

            finally:
                try:
                    mail.close()
                except Exception:
                    pass
                try:
                    mail.logout()
                except Exception:
                    pass

        except Exception as e:
            raise ConnectionError(f"IMAP operation failed: {e}") from e
