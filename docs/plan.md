# AWS Waste Finder — Long-term plan

## Idea in one line
A read-only Python CLI that scans an AWS account for idle EC2, unattached EBS, old snapshots, and unused Elastic IPs, and outputs a prioritized CSV with estimated monthly savings.

## Target customer
- Primary portfolio audience: hiring managers for FinOps roles — Bright Vision (Cloud FinOps Analyst), New York Life (Senior FinOps Engineer), Procore (Staff FinOps Analyst, Enterprise AI)
- Real users: SMBs spending $10,000–$100,000/month on AWS with no dedicated FinOps person — the same S.Y.T. customer as the 30-day cost optimization assessment

## Why this project, why now
AI Spend Tracker proves Tarriq can scope an AI-cost problem for SMBs. Waste Finder proves the other half: classic AWS FinOps — find waste, quantify it in dollars, hand over a cleanup list, don't break anything doing it.

Together they make the pattern clear on GitHub: 1) AI spend, 2) AWS waste, 3) one more based on which track wins.

## MVP scope (v1)
- 4 checks only:
  1. Idle EC2 — running, avg CPU < 5% over last 14 days (CloudWatch)
  2. Unattached EBS volumes — state `available`
  3. Old snapshots — age > 90 days, not referenced by a current AMI
  4. Unassociated Elastic IPs
- Output: CSV sorted by estimated monthly savings (highest first) + terminal summary with total and top 5
- Flags: `--region`, `--profile`, `--days` (default 14), `--output` (default `waste-report.csv`)
- Read-only only. No delete / stop / modify code path in v1.

Out of scope for v1: multi-region in one run, load balancers, NAT gateways, Savings Plans / RI math, HTML report, auto-remediation, Slack/email alerts, storing credentials.

## Savings methodology (estimates, not a bill)
Baseline is public on-demand pricing, us-east-1, labeled `estimated_monthly_savings_usd` in the CSV:
- EC2: instance on-demand hourly × 730 hrs/mo. If the instance is covered by a Savings Plan / RI, actual cash savings are lower — v1 flags this as a limitation, v1.2 adds a coverage check.
- EBS: gp3 $0.08/GB-mo, gp2 $0.10/GB-mo, io1/io2 at published rates, based on volume size in GB
- Snapshots: $0.05/GB-mo, based on snapshot size in GB
- Elastic IP unassociated: $0.005/hr ≈ $3.65/mo

Rules are documented in code and in the CSV header notes so a reviewer can see exactly how a number was produced. No black-box savings claims.

## Stack and costs
- Python 3.11+, boto3 only
- AWS APIs: EC2 Describe*, CloudWatch GetMetricStatistics
- Cost to run: $0 for the tool itself; CloudWatch GetMetricStatistics calls are within normal free / low-volume usage for a single-account scan
- Build approach: Built with Claude Code, in small increments, read-only first

## IAM — least privilege, read-only
Sample policy in `docs/iam-policy.json`:
- `ec2:DescribeInstances`, `DescribeVolumes`, `DescribeSnapshots`, `DescribeImages`, `DescribeAddresses`, `DescribeRegions`
- `cloudwatch:GetMetricStatistics`, `ListMetrics`
- No `Terminate*`, `Delete*`, `Stop*`, `Release*` permissions at all

## Phases and gates
1. **Spec + starter code (Dec 2026):** This plan, README, and `src/waste_finder.py` skeleton with the 4 checks stubbed and the CSV writer working. 30 min/week pace.
2. **v1 working (Jan 2027):** Real boto3 calls, tested against a personal / sandbox AWS account, sample report in `examples/`. Gate: CSV matches a manual Cost Explorer / console spot-check on 5 resources.
3. **GitHub + LinkedIn + resume (when v1 works):** Public repo under TarriqGuient, pin it, add as LinkedIn Project, add one line to the Projects section on the base + tailored resumes — same playbook as AI Spend Tracker.
4. **v1.1 / v1.2 (Spring 2027):** Multi-region, idle load balancers, HTML report, Savings Plans coverage flag — only if validation / hiring feedback says it's worth it.

## How it ties to S.Y.T.
Waste Finder finds it, S.Y.T. fixes it:
- Free tool / GitHub repo = credibility + lead magnet
- S.Y.T. 30-day cost optimization assessment = the paid fix, with the Waste Finder CSV as the starting point
- Monthly advisory = keep the waste from coming back

No published price for the S.Y.T. service in this repo — pricing is discussed after a discovery call, per S.Y.T. policy.

## Priority
Long-term, alongside other work. Full-time job search first. S.Y.T. closes the $1,550/mo income-target gap now. Waste Finder capped at 30 min/week, same as AI Spend Tracker. Do not rush it — a working, honest v1 beats a rushed, over-claimed one.
