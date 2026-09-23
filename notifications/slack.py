# notifications/slack.py
# Sends a Slack notification via an incoming webhook URL on backup completion/failure.
# Uses stdlib urllib rather than adding a new dependency for one POST request.

import json
import urllib.request
import urllib.error


def send_slack_notification(webhook_url: str, message: str) -> bool:
    """Post a message to a Slack incoming webhook.

    Never raises — a notification failure is logged by the caller but must not
    fail the backup/restore operation itself.
    """
    if not webhook_url:
        return False

    payload = json.dumps({"text": message}).encode("utf-8")
    request = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status == 200
    except (urllib.error.URLError, urllib.error.HTTPError):
        return False
