# Changelog

Versions are `major.minor.patch`, set in `whmd/__init__.py` (`__version__`). Every pull
request that changes behaviour bumps it and adds its line under that version: a fix raises
the patch number, a new feature the minor number. Each release is tagged `vX.Y.Z` on GitHub.

## 0.6.0 (2026-12-19)

- With the local model on, `whmd inbox` and `whmd run` ask it about every new reply, not only
  the ones the rules cannot place. When it reads a reply differently from the rules, nothing
  is marked automatically and both readings are shown ("rules say acknowledged, model says
  no_data, read it").
- The rules now recognise "no personal data linked to the e-mail address" (no data),
  "confirm control of your e-mail address" (identity check) and "must be submitted through
  our preferences/portal" (form), even when the reply also thanks you for the request.
- README: the real symptom of macOS blocking the daily job ("No module named whmd") and how
  to give Python Full Disk Access by dragging it in.

## 0.5.0 (2026-12-18)

- `whmd run`: a daily check that collects replies (same scope as `whmd inbox`) and lists
  new replies, overdue requests and deadlines in the next 3 days; `--notify` shows them in
  one macOS notification, and also says when Gmail must be reconnected. It never sends.
- `whmd schedule` prints a launchd job that runs `whmd run --notify` once a day.

## 0.4.0 (2026-12-17)

- Renamed the command and package from `whm` to `whmd` (who has my data), matching the
  project's name: run `python3 -m whmd …`. Entries below use the old name.

## 0.3.0 (2026-12-16)

- Optional local model (Ollama), off unless `private/llm.json` turns it on and only on this
  computer: `whm inbox` asks it about replies the rules cannot place and shows its
  suggestion without applying it; `whm summarize <company>` summarises an answer and its
  readable attachments into `summary.txt`; `whm llm check` tests it.

## 0.2.1 (2026-12-16)

- Registry: ZoomInfo's replies (zoominfo.com) are collected by `whm inbox`, though it has no
  privacy e-mail; what its web form does.

## 0.2.0 (2026-12-16)

- `whm reply <company> <file> --confirm` answers a company inside the request's Gmail
  thread: to its latest message, or to our letter as a reminder if it has not answered.
  Only recipients on the company's own domains are allowed; without `--confirm` it only
  shows the reply.

## 0.1.2 (2026-12-16)

- `whm inbox` reads replies that put HTML in their text part, no longer takes colour codes
  for ticket numbers, and knows more phrasings ("thank you for your message", "forwarded
  to the appropriate team", "we do not respond … at this e-mail address").
- Registry: first replies from Dealfront, RocketReach and Seamless.

## 0.1.1 (2026-12-16)

- Registry: current privacy contacts for People Data Labs (DPO), Dealfront (now Leadfeeder),
  RocketReach and Seamless, checked on their own pages; how to fill ZoomInfo's form.

## 0.1.0 (2026-12-16)

First release: GDPR requests to B2B contact-data companies, sent and followed up from
your own Gmail, with personal data kept out of the repository.

### Letters and sending
- `whm draft <company>` writes an Art. 15 access request (English or German) from your
  profile into `private/outbox/`: a copy of the data, the source and date of each item, the
  customers who received it, and a request not to delete anything before answering.
- `whm draft <company> --kind erasure` writes an erasure request: erasure (Art. 17),
  objection to direct marketing (Art. 21(2)), people with the same name left alone, a
  minimal suppression list, and every recipient informed and named (Art. 19).
- `whm send <companies> --confirm` sends drafted letters through Gmail and records them as
  sent; without `--confirm` it only shows what it would send.
- `whm draft` can be run again while a letter is unsent; it refuses a profile with invalid
  JSON or with sample values left in it. Optional `title` (Mr, Ms, Dr…; Herr/Frau in German).
- Letters to companies outside the EEA explain why the GDPR applies to them (Art. 3(2)).

### Replies
- `whm inbox` collects the companies' replies and attachments into `private/responses/`.
  It reads only the threads `whm send` started and mail from each company's own domains;
  no other mail is listed or read.
- Replies are sorted on the company's own words (quoted text and our letter are ignored):
  acknowledgements and deadline extensions are recorded automatically, anything else
  (data received, no data, ID requested, "use our form") is suggested; ticket numbers are shown.

### Tracking
- Request tracker in `private/requests.sqlite`: `whm status` shows every request with its
  one-month deadline and flags overdue ones; `whm mark` records each new status.

### Companies
- Registry of 26 contact-data companies (`brokers/registry.json`), with privacy contacts
  checked on each company's own pages, legal entities, how to proceed and what happened
  when requests were sent. `whm brokers` lists them; `BROKERS.md` is generated from it.
- Weekly check that every privacy e-mail domain still exists and accepts mail.

### Privacy safeguards
- `private/` and secret files are git-ignored; a pre-commit hook and a CI check block any
  commit that contains them or a value from your profile.
- `whm gmail connect` / `check`: Gmail API access (send and read only) with the standard
  library; the token stays in `private/`.
- Sample profile in `examples/profile.example.json`.
