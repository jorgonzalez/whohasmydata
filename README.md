# whohasmydata

Find out which B2B contact-data companies (Lusha, ZoomInfo, Apollo, Cognism…) hold
your personal data, how they got it, and have it deleted.

whohasmydata is a small toolkit that an AI agent (Claude Code) runs for you. It:

1. keeps a list of the companies that trade in contact data and how to reach their
   privacy teams;
2. writes GDPR requests to them: first an **access request** (Art. 15: what data do
   you hold, where did you get it, who did you give it to), later, if you choose,
   an **erasure request** (Art. 17);
3. tracks every request: when it was sent, when the one-month deadline runs out,
   what came back;
4. keeps all your personal data in a local `private/` folder that never reaches git.

Nothing is sent to a company without your approval.

## Install

Requirements: macOS or Linux, `git`, Python 3.9 or newer (no other packages).

1. Clone the repository:
   ```sh
   git clone https://github.com/jorgonzalez/whohasmydata.git
   cd whohasmydata
   ```
2. Turn on the hook that stops personal data from being committed:
   ```sh
   git config core.hooksPath hooks
   ```
3. Create your private profile and fill it in:
   ```sh
   mkdir -p private && chmod 700 private
   cp examples/profile.example.json private/profile.json
   ```
   Edit `private/profile.json`: your name (and optionally a title such as Mr or Ms), the
   e-mail you send from, old work
   e-mails, the phone number you are being called on, LinkedIn URL, employers.
   Set `"share": false` on anything that must not be sent to companies.

## Usage

**[BROKERS.md](BROKERS.md)** lists every company, how to reach its privacy team, how to
proceed and what happened when requests were sent. The same list on the command line
(priority 1 = confirmed to hold and sell private contact data, 2 = large databases and
original sources, 3 = smaller contact finders, 4 = caller-ID apps):

```sh
python3 -m whm brokers
python3 -m whm brokers --priority 2
```

The list is in `brokers/registry.json`; BROKERS.md is generated from it
(`python3 -m whm brokers --markdown > BROKERS.md`, a test fails if it is out of date). Each entry says where its contact details come
from (`contact_confidence`); check the company's live privacy page before sending.
Contacts marked "datarequests.org" come from the open
[Datenanfragen.de company database](https://github.com/datenanfragen/data) (CC0).

Write an access request (Art. 15 GDPR): what data the company holds about you, where
it got each item, and which customers received it. The letter goes to
`private/outbox/`, in German for German companies and in English otherwise, with the
address or web form to send it through on top:

```sh
python3 -m whm draft lusha
```

Read it, send it from the e-mail address in your profile (or paste it into the
company's web form), then record that it was sent.

Track requests (stored in `private/requests.sqlite`):

```sh
python3 -m whm status              # every request, its deadline, OVERDUE flags
python3 -m whm status --history    # plus each status change
python3 -m whm mark lusha sent     # record a new status (see `python3 -m whm mark -h`)
python3 -m whm mark lusha id_requested --note "asks for a passport copy"
```

Companies must answer within one month of receiving a request (Art. 12(3) GDPR), or
within three months if they tell you they need longer (`extended`).

## Your personal data

- Everything personal lives in `private/`: your profile, the request tracker, the
  letters and the companies' replies. `private/` is in `.gitignore`.
- `scripts/check_no_private_data.py` fails if a tracked file is private, and (in the
  pre-commit hook) if any staged file contains a value from your profile. CI runs it too.

## Development

- Run the tests: `python3 -m unittest discover -s tests -v`
- Run the personal data check: `python3 scripts/check_no_private_data.py`
- CI (`.github/workflows/tests.yml`) runs both on every pull request; the `unittest`
  check must pass before merging into `main`.

## License

GPL-3.0, see [LICENSE](LICENSE).
