# AWS Waste Finder

A small, read-only FinOps tool that finds idle AWS resources and estimates what they're costing you every month — then spits out a CSV you can actually act on.

Built by Tarriq Guient ([@TarriqGuient](https://github.com/TarriqGuient)) — FinOps Certified Practitioner, AWS Solutions Architect Associate, AWS AI Practitioner. Founder of S.Y.T. — See Your Tangibles LLC (sytfinops.com).

## The problem

Most AWS waste isn't a big mistake. It's a dozen small ones that nobody cleans up:

- An EC2 instance that was spun up for a test and never turned off
- EBS volumes left behind after an instance is terminated
- Snapshots from 2023 that nobody needs anymore
- An Elastic IP sitting unattached, billing $0.005/hour

For an SMB spending $10,000–$100,000/month on AWS with no dedicated FinOps person, that waste is invisible until someone looks for it. Enterprise tools start around $1,000+/month. AWS Cost Explorer shows you the total, but it doesn't hand you a prioritized cleanup list.

## Who it's for

- SMB owners / ops managers on AWS with no FinOps person
- FinOps / cloud cost teams doing a first-pass waste review
- Anyone who wants a quick, read-only check before a deeper S.Y.T. assessment

## What it finds (v1)

1. **Idle EC2 instances** — running, average CPU under 5% over the last 14 days
2. **Unattached EBS volumes** — state `available`, still billing by the GB
3. **Old snapshots** — over 90 days old and not attached to a current AMI
4. **Unassociated Elastic IPs** — allocated but not attached to anything

Each finding includes the resource, region, age / utilization, and an estimated monthly savings.

## What it does

```
python src/waste_finder.py --region us-east-1 --days 14 --output waste-report.csv
```

Output:
- `waste-report.csv` — one row per finding, sorted by estimated monthly savings, highest first
- A plain-English summary in the terminal: total estimated monthly savings, savings by category, and the top 5 findings

Example output is in `examples/sample-report.csv`.

## What it does NOT do

- **It never deletes, stops, or modifies anything.** Read-only by design.
- No live dashboard, no auto-remediation, no Slack alerts in v1
- No Savings Plans / Reserved Instance recommendations in v1 — that's a separate analysis

You review the CSV, you decide what to clean up.

## How savings are estimated

Estimates use public on-demand pricing for us-east-1 as a baseline, and are labeled as estimates in the CSV — not a bill:

- EC2: instance type on-demand hourly rate × 730 hours/month
- EBS: gp3 $0.08/GB-month, gp2 $0.10/GB-month, io1/io2 at their published rates
- Snapshots: $0.05/GB-month
- Elastic IP (unassociated): $0.005/hour = ~$3.65/month

Actual savings depend on your region, pricing model, and whether the resource is covered by a Savings Plan or Reserved Instance. See `docs/plan.md` for the full methodology.

## Safety

- Read-only IAM permissions only. A sample least-privilege policy is in `docs/iam-policy.json`.
- No credentials are stored by the tool. It uses your existing AWS CLI profile / environment credentials.
- `--dry-run` is the default behavior — there is no write mode in v1 at all.

## Tech stack

- Python 3.11+, boto3 only — no other dependencies in v1
- AWS APIs used: EC2, EBS, CloudWatch (CPU utilization), Cost Explorer is *not* required in v1
- Runs from your laptop or a CI job, one region at a time in v1

## Roadmap

- **v1 — Now:** The 4 checks above, CSV + terminal summary, one region
- **v1.1:** Multi-region run, idle load balancers, stopped instances with attached volumes
- **v1.2:** HTML report, Savings Plans / RI coverage flag so you don't double-count savings
- **Later, with S.Y.T.:** Waste Finder finds it, S.Y.T. fixes it — 30-day cost optimization assessment, monthly advisory

Full plan is in `docs/plan.md`.

## Status

Long-term portfolio project, alongside full-time job search and S.Y.T. — See Your Tangibles LLC. Job search first, S.Y.T. to close the income gap now, Waste Finder built slowly in the background — same pace as AI Spend Tracker.

Pairs with [AI Spend Tracker](https://github.com/TarriqGuient/ai-spend-tracker): one is AI spend, one is AWS waste.

## Related

- S.Y.T. website: https://sytfinops.com
- S.Y.T. LinkedIn: https://linkedin.com/company/sytfinops

## License

MIT — see `LICENSE`.
