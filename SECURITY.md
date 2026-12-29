# Security Policy

## Supported configuration

FindTrack AI is an academic prototype designed to run **locally**
(as a Flask application with a local SQLite database). Only the latest
`main` branch receives fixes.

## Reporting a vulnerability

This is a student project — there is no paid bug-bounty program. If you find
a security issue, please open a GitHub issue with the label `security` or
contact the repository owner directly, including:

- what is vulnerable (file/endpoint),
- steps to reproduce,
- the impact you observed.

Please do not include real personal data in reports.

## Security model (short version)

- **Human verification is mandatory.** AI similarity candidates are always
  `PENDING human verification`; the software never declares a person found.
- **Privacy by approval.** Public pages expose only officer-approved fields;
  family contact details, private addresses, investigation notes and AI
  candidate crops are never published.
- **Local-first secrets.** Configure the Flask app with the root `.env` file;
  never commit secret keys, Telegram credentials, or camera credentials.
- **Private media.** Uploaded evidence is served through the Flask app's
  protected media routes; public case images require approval and consent.
- **Camera credentials.** Camera passwords are encrypted at rest and are not
  returned by the camera APIs.

See [the application README](README.md) for setup and safe-use guidance, and
[the test report](docs/TESTING_REPORT.md) for verified controls.

## Known safe defaults

| Setting | Default | Note |
|---------|---------|------|
| Admin account | `admin / Admin@12345` on a fresh database | change immediately; set `FINDTRACK_ADMIN_PASSWORD` before first start |
| Flask secret key | development fallback if unset | set a unique `FINDTRACK_SECRET_KEY` in `.env` |

## Scope exclusions

- The application is designed for authorized missing-person assistance only;
  it must not be deployed as a public surveillance or biometric
  identification service.
- No hidden recording / unauthorized CCTV integration exists in the code and
  must not be added.
