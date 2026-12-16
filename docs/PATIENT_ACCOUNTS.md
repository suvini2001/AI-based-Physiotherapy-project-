# Patient accounts and access

How patients sign up, how a physiotherapist gets access, and how a forgotten
password is reset. Code: `backend/patient_accounts.py`, `backend/mailer.py`.

## Rules

- **Only the patient controls their account.** A clinician cannot create a
  patient login, see a password or reset it.
- **A clinician sees a patient only after the patient shares a code.** Every
  clinician route checks this (`require_patient_access` in `backend/main.py`).
  Prescribing does not give access.
- **The patient can remove a physiotherapist's access** at any time
  (Settings → *Who can see my record*).
- **Measurements come only from the server's AI sessions or a registered
  device.** `/api/sync` and the upload routes refuse a browser sign-in.

## Flows

| Who | Where | What happens |
|---|---|---|
| Patient | Sign-in page → *Create an account* | Name, email, password. Gets a `PT…` ID. |
| Patient | Settings → *Get a code for my physiotherapist* | One-time code like `K7M2-Q9XP`, valid 24 hours. |
| Clinician | Patients → *Add patient with code* | Enters the code; the patient joins their list. |
| Patient | Sign-in page → *Forgot your password?* | Enters `PT…` ID or email; a link is emailed (valid 30 minutes, works once). |
| Patient | Link from the email → *Choose a new password* | New password; every older sign-in ends. Records stay on the same `PT…` ID. |
| Patient | Settings → *Sign-in and password* | Change email (needs the password) or password. |

The forgot-password answer is always the same, so it does not reveal which IDs
or emails exist. Reset links and share codes are stored only as SHA-256 hashes.

## Email setup

Set these in `backend/.env` (local) or `deploy/.env` (Docker):

```
APP_URL=http://localhost:8080          # where the link in the email points
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=you@gmail.com
SMTP_PASSWORD=<Gmail App Password>     # Google Account > Security > App passwords
SMTP_FROM=PhysioAI <you@gmail.com>
```

Without `SMTP_HOST`, nothing is sent: the email, including its link, is printed
in the backend window and appended to `backend/dev_mail.log` (git-ignored). Fine
for testing, never for real patients.

## Older databases

New columns (`patients.email`, `patients.token_version`, …) are added
automatically when the backend starts (`backend/schema_upgrade.py`). Patients
created before this change have no email: they should add one in Settings,
otherwise they cannot reset a forgotten password.
