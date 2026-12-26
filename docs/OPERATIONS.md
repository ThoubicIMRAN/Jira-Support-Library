# Operations: background sender

The background sender posts queued customer messages to Jira: satisfaction requests after a
resolve, confirmed reminders, internal escalations, and no-response closing messages.

## What it sends, and when

| Message | Queued by | Sent when |
|---|---|---|
| Satisfaction request (first) | Automatically, when a ticket moves to a Done status | Next pass inside the reminder window |
| Satisfaction reminder (second) | Automatically, with the first | Next business day at 09:00 UTC, unless the customer replied or a score exists |
| Reminder | The agent, after reading and confirming the text | Next pass inside the reminder window; skipped if the ticket is paused |
| Escalation | The agent, after reviewing the ticket | Next pass; posted as an internal note |
| No response close | The agent, after reviewing the ticket | Next pass; the agent still transitions the ticket |

Nothing is sent outside the reminder window (`REMINDER_START_HOUR` to `REMINDER_END_HOUR`, weekdays, in `REMINDER_TIMEZONE`).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `OUTBOX_INTERVAL_SECONDS` | 300 | Time between passes |
| `OUTBOX_MAX_ATTEMPTS` | 3 | Failed sends before a message is marked failed |
| `SATISFACTION_REQUESTS_ENABLED` | true | Turns automatic satisfaction requests on or off |
| `STALE_WAITING_DAYS` | 7 | Days before a waiting ticket appears under Stale |
| `REMINDER_TIMEZONE` | UTC | Zone for the window |

## Running it

Run exactly one worker process.

- Test once: `python scripts/run_outbox_worker.py --once`
- Run continuously: `python scripts/run_outbox_worker.py`
- Windows service: install with NSSM, pointing at the Python in your virtual environment, with the working directory set to the project folder and the same `.env` as the app.
- Scheduled task: run with `--once` every five minutes if a continuous service is not allowed.

## Safety rules

- Each Jira post carries an idempotency key (`outbox-<id>`), so a retry after a timeout does not post twice.
- A failed send is retried after 15 minutes, then marked failed. Failed rows stay in the table for review.
- Each message is posted with the Jira credentials of the agent who queued it.
- Every queue, send, skip, and cancel is written to the audit log.

## Before going live

The satisfaction and no-response wording in `services/outbox.py` are drafts. Have your team approve them first.
