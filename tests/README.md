# Flask test suite

Run the complete application test suite from the repository root:

```bat
venv\Scripts\python.exe -m pytest tests -q
```

Or activate the virtual environment first and run:

```bat
python -m pytest tests -q
```

The tests use an isolated temporary SQLite database; they do not modify the
application database in `database\findtrack.db`.

The suite covers authentication and authorization, missing-person cases,
uploads, sightings, verification, AI availability and similarity, cameras,
Telegram notification handling, reports, and database integrity. Hardware
checks that require a physical camera or real Telegram credentials are not
part of the automated suite.

See [the testing report](../docs/TESTING_REPORT.md) for previously verified
results and hardware-dependent checks.
