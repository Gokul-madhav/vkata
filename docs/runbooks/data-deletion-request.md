# Runbook: "Delete my data"

A person who was called, or a business that uses Vakta, asks for their data to be deleted (DPDP Act). This is a working guide, **not legal advice**: let your lawyer confirm the deadlines and what you must keep.

## A person who was called

The business that called them decides about their data. Vakta works for that business. If the person writes to you, pass it on the same day and make sure it is done.

1. **Check who is asking.** Ask them to write or call from the number itself. Do not ask for identity papers unless your lawyer says so.
2. In the business's account, an **admin** opens **Contacts → the person → Erase personal data**. If the person is not in Contacts any more: **Compliance → Do-not-call list → Add number → Also erase everything**.
3. If the same number is in more than one business, each business has its own copy and must do it too.

What this removes at once: name and number, the words said on calls, summaries, follow-ups, bookings, lead-form answers. Recordings can no longer be played, and the files are deleted by a background job: our copy and Plivo's. If something is down at that moment, the job tries again every hour until both are gone. The number stays on the **do-not-call list** for good, so that nobody calls it again by accident.

Uploaded contact files are not kept: a file is deleted when its import ends (24 hours at most if it was never finished), its list of problem rows after 24 hours. Files and lists that name an erased person are deleted right after the erasure.

What stays for a while:

| Where | Gone after |
|---|---|
| Deleted recording files, recoverable in S3 | 7 days |
| Database copies | 14 days |
| Disk copies | 7 days |
| Program logs (no conversations) | 30 days |
| Plivo's own call log (numbers and times) | ask Plivo, or delete in their console |
| Google Sheets, HubSpot, Slack, webhooks the business connected | the business deletes them there |

So a truthful answer is: *"Your data is deleted now, and the last safety copies are gone within 14 days. We keep only your number, on the do-not-call list."* **If you restore a database copy in those 14 days, erase the person again.** Keep a short list of requests for that (date and contact ID, not the name).

Check that the recording files are really deleted. On the server, a minute later:

```bash
cd /opt/vakta && scripts/prod/dc.sh logs --since 2h worker-slow | grep -E "purge_recordings|clean_files|retention"
```

## A business that leaves

There is **no button for this yet**, and no script. Until there is:

1. Let them download what they need (call exports).
2. Pause their campaigns and unlink their numbers.
3. Ask a developer to delete the business and its files (`orgs/<id>/…` and `recordings/<id>/…` in the S3 data bucket) after taking a copy. Do not try it by hand in the database.
4. Keep invoices and payment records as long as tax law says.

## Write it down

For each request: date, what was asked, what was done, by whom, and the date the last copies disappear.
