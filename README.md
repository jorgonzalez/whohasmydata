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

4. Optional: connect Gmail, so the agent can send requests and read replies itself
   (see [Gmail connection](#gmail-connection)).

## Usage

**[BROKERS.md](BROKERS.md)** lists every company, how to reach its privacy team, how to
proceed and what happened when requests were sent. The same list on the command line
(priority 1 = confirmed to hold and sell private contact data, 2 = large databases and
original sources, 3 = smaller contact finders, 4 = caller-ID apps):

```sh
python3 -m whmd brokers
python3 -m whmd brokers --priority 2
```

The list is in `brokers/registry.json`; BROKERS.md is generated from it
(`python3 -m whmd brokers --markdown > BROKERS.md`, a test fails if it is out of date). Each entry says where its contact details come
from (`contact_confidence`); check the company's live privacy page before sending.
Contacts marked "datarequests.org" come from the open
[Datenanfragen.de company database](https://github.com/datenanfragen/data) (CC0).

Write an access request (Art. 15 GDPR): what data the company holds about you, where
it got each item, and which customers received it. The letter goes to
`private/outbox/`, in German for German companies and in English otherwise, with the
address or web form to send it through on top:

```sh
python3 -m whmd draft lusha
```

Once you have the company's answer and decide its data should go, write an erasure
request (Art. 17 GDPR). It also objects to direct marketing (Art. 21(2) GDPR, which needs
no reason), asks them not to touch people with the same name, to keep only the minimum
on a suppression list, and to tell every recipient and name them to you (Art. 19 GDPR):

```sh
python3 -m whmd draft lusha --kind erasure
```

Read it, then send it (`whmd send` takes the same `--kind`). With Gmail connected (see [Gmail connection](#gmail-connection)):

```sh
python3 -m whmd send apollo kaspr            # shows exactly what would be sent; sends nothing
python3 -m whmd send apollo kaspr --confirm  # sends through Gmail and records them as sent
```

Replies are collected with:

```sh
python3 -m whmd inbox
```

It asks Gmail only for the threads `whmd send` started and for mail from each company's own
domains since the request was sent; your other mail is never listed or read. Replies and
their attachments go to `private/responses/<company>/`. Acknowledgements and deadline
extensions are recorded automatically; for anything else (data received, no data, ID
requested) it suggests the `whmd mark` command to run after reading the reply.

To answer a company (for example when it asks for more details, or as a reminder when
it has not answered), write the text into a file in `private/outbox/` and:

```sh
python3 -m whmd reply seamless private/outbox/seamless-reply.txt            # shows it; sends nothing
python3 -m whmd reply seamless private/outbox/seamless-reply.txt --confirm  # sends it in the same thread
```

The reply goes to the company's latest message in the request's thread, or to the address
the letter went to if the company has not answered. It refuses any recipient outside the
company's own domains.

Without Gmail, send it yourself from the e-mail address in your profile (or paste it into
the company's web form) and record it with `python3 -m whmd mark <company> sent`.

Track requests (stored in `private/requests.sqlite`):

```sh
python3 -m whmd status              # every request, its deadline, OVERDUE flags
python3 -m whmd status --history    # plus each status change
python3 -m whmd mark lusha sent     # record a new status (see `python3 -m whmd mark -h`)
python3 -m whmd mark lusha id_requested --note "asks for a passport copy"
```

Companies must answer within one month of receiving a request (Art. 12(3) GDPR), or
within three months if they tell you they need longer (`extended`).

### Daily check (macOS)

`whmd run` does what `whmd inbox` does and then looks at the deadlines. It never sends
anything. With `--notify` it shows one macOS notification when something needs you:
new replies, requests past their deadline, deadlines in the next 3 days, or a Gmail
connection to renew. On a quiet day it stays silent.

```sh
python3 -m whmd run              # once, by hand
```

To run it every day at 9:00 (launchd; a Mac that is asleep then runs it when it wakes):

```sh
python3 -m whmd schedule > ~/Library/LaunchAgents/io.github.whohasmydata.daily.plist
launchctl load ~/Library/LaunchAgents/io.github.whohasmydata.daily.plist
launchctl start io.github.whohasmydata.daily     # optional: run it now to try it
```

`--hour` and `--minute` choose another time. Each run is appended to `private/run.log`.
If the log shows "No module named whmd" (or "Operation not permitted") while the same
command works in Terminal, macOS is blocking background access to `~/Documents`. Give
Python Full Disk Access: open System Settings → Privacy & Security → Full Disk Access and
drag in, from Finder, both the program the plist starts and the app it hands over to. The
file picker refuses them, but dragging works. For the Python of Apple's Command Line Tools
these are:

```
/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/bin/python3.9
/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/Resources/Python.app
```

(`open -R <path>` shows each in Finder.) This lets any script run by that Python read the
whole disk; the alternative is to keep the project outside `~/Documents`. Then
`launchctl start io.github.whohasmydata.daily` and check `private/run.log`. To stop it:

```sh
launchctl unload ~/Library/LaunchAgents/io.github.whohasmydata.daily.plist
rm ~/Library/LaunchAgents/io.github.whohasmydata.daily.plist
```

While the Google app is in "Testing" mode the Gmail connection lasts 7 days; the
notification tells you when to run `python3 -m whmd gmail connect` again.

## Optional: a local language model

The tool works without any language model. If you run [Ollama](https://ollama.com) on your
computer, it can help with two things, and only suggests:

- `whmd inbox` (and `whmd run`) ask it about every new reply and print its suggestion
  (never applied: you read the reply and run `whmd mark`). The phrase rules can match a
  polite "we received your request" and miss what matters ("no data for the address you
  wrote from"): when the model reads a reply differently, nothing is marked automatically
  and both readings are shown.
- `whmd summarize <company>` summarises the company's latest answer and its plain-text
  attachments (CSV, JSON, TXT…; not PDF) into `summary.txt` next to them: the data held,
  sources, recipients, and which questions were not answered.

To switch it on:

```sh
cp examples/llm.example.json private/llm.json   # set "enabled": true and your model (ollama list)
python3 -m whmd llm check
```

Only servers on this computer (127.0.0.1, localhost) are accepted, so the replies, which
contain your personal data, never leave it. `gpt-oss:20b` with `"think": "low"` works well
(about 5 seconds a reply on a recent Mac); for qwen3 models use `"think": false`.

## Gmail connection

Once per Gmail account, about 10 minutes, in the [Google Cloud console](https://console.cloud.google.com):

1. Create a project (e.g. `whohasmydata`) and enable the **Gmail API**.
2. **Google Auth Platform → Get started**: app name, your e-mail as support and developer
   contact, audience **External**. Leave the logo and app domain empty: a logo makes Google
   require a review.
3. **Audience → Test users**: add the Gmail address you will connect. While the app is in
   "Testing", only listed test users can approve it, and Google asks you to approve again
   every 7 days.
4. **Clients → Create client → Desktop app**, download the JSON and save it as
   `private/gmail_client.json`.
5. Connect, approve in the browser ("Google hasn't verified this app" → Advanced → continue,
   it is your own app):
   ```sh
   python3 -m whmd gmail connect
   python3 -m whmd gmail check     # shows the account and the addresses it can send from
   ```

The agent asks only to **send** and **read** e-mail. The token is stored in
`private/gmail_token.json`.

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


A weekly workflow also checks that every privacy address's domain can still receive mail
(`python3 scripts/check_addresses.py`, public DNS only). If it fails, look up the company's
current contact on its own site and update `brokers/registry.json`.

## License

GPL-3.0, see [LICENSE](LICENSE).
