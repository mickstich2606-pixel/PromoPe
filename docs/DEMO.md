# Demo script

Run this from the project folder, on seed 42 in `data/out`. The score is a pass: match 100%, finding 100%, filed automatically and correct 87.5%, valid deductions filed 0.

```bash
make eval DATA_DIR=data/out
```

The limit is ₹2,00,000. A dispute is filed only when the finding is invalid or partial and the disputable amount is at or under that limit. Everything else waits for the analyst.

Two lines from the current results:

| Line | What happened | Why |
| --- | --- | --- |
| D001 | Filed automatically. Wrong stores, ₹1,40,000. | Invalid, and the amount is under the limit. |
| D043 | Analyst queue. Wrong stores, ₹3,00,000. | The same finding, and the amount is over the limit, so nobody files it unattended. |

Show the desk after `make ui`, or the studio at http://127.0.0.1:5174/ with the desk on port 8765. Open the filed line and the analyst line. The cloud steps are in `docs/DEPLOY_AZURE.md`.
