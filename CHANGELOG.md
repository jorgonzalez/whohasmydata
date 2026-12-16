# Changelog

Versions are `major.minor.patch`, set in `whm/__init__.py` (`__version__`).

## Unreleased

- Erasure letter in English and German (`whm draft <company> --kind erasure`): erasure,
  objection to direct marketing, people with the same name left alone, minimal
  suppression list, recipients informed and named.
- Weekly check (`scripts/check_addresses.py`, workflow `check-addresses`) that every privacy
  e-mail domain in the registry still exists and accepts mail.
- `whm inbox` sorts replies on the company's own words: quoted text and lines from our letter
  are ignored, "no need to use our form" is not a demand, "use our form" counts only when
  e-mail is refused, and the company's ticket number is shown.
- `whm inbox` collects the companies' replies (with attachments) into private/responses/:
  only the threads `whm send` started and mail from each company's own domains. It marks
  acknowledgements and extensions itself and suggests every other status. Registry entries
  can list extra `reply_domains`.
- Registry: first replies from Apollo and Kaspr (automatic acknowledgements; their forms are optional).
- `whm send <companies> --confirm` sends drafted letters through Gmail, records them as
  sent and keeps each e-mail's thread for finding replies; without `--confirm` it only
  shows what it would send.
- Registry: privacy contacts for Truecaller (DPO), Pipecorn (company behind it and its only
  e-mail), Sync.ME, Lead411 and Adapt.io; contacts that only third-party guides gave are now
  checked on the companies' own pages (Wiza's DPO address differs from what guides say).
- ZoomInfo: its EEA privacy policy (December 2026) only names a web form, so the registry
  no longer lists privacy@zoominfo.com. Apollo's EEA representative and DPO, Kaspr's address.
- Personal data guard: `private/` and secret files are git-ignored, and a pre-commit
  hook plus a CI check block any commit that contains them or a value from your profile.
- Sample profile in `examples/profile.example.json`.
- Registry of 26 contact-data companies and their privacy contacts, listed with
  `python3 -m whm brokers`.
- Request tracker in `private/requests.sqlite`: `whm status` shows every request with
  its one-month deadline and flags overdue ones; `whm mark` records each new status.
- `whm draft <company>` writes an Art. 15 access request (English or German) from your
  profile into `private/outbox/`: it asks for a copy of the data, its source and who
  received it, and asks the company not to delete anything before answering.
- `whm draft` refuses a profile with invalid JSON or with sample values left in any
  field that would go into a letter, and says which fields.
- `whm draft` can be run again while a letter is still unsent, to rewrite it after
  editing the profile. Letters skip name variants that repeat your full name.
- Optional `title` in the profile (Mr, Ms, Dr…), shown before your name in letters;
  German letters use Herr/Frau.
- Access letters also ask when each item was first obtained and when it was updated.
- BROKERS.md: readable list of all companies with contacts, how to proceed with each and
  what happened when requests were sent, generated from the registry.
- `whm gmail connect` / `whm gmail check`: connect to Gmail through the Gmail API (send and
  read only), standard library only; the token is kept in `private/`.
