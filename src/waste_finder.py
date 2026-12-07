#!/usr/bin/env python3
"""
AWS Waste Finder — v1 starter

Read-only FinOps scan: idle EC2, unattached EBS, old snapshots,
unassociated Elastic IPs. Outputs a CSV sorted by estimated
monthly savings, plus a terminal summary.

Safety: this script makes NO write calls to AWS. It only calls
Describe* and CloudWatch GetMetricStatistics. See docs/iam-policy.json
for the least-privilege read-only policy.

Usage:
    python src/waste_finder.py --region us-east-1 --days 14 --output waste-report.csv
    python src/waste_finder.py --region us-east-1 --profile my-profile --days 30

Savings are ESTIMATES based on public on-demand pricing (us-east-1
baseline). See README.md / docs/plan.md for methodology.
Requires: Python 3.11+, boto3 (`pip install boto3`)
"""

import argparse
import csv
import sys
from datetime import datetime, timedelta, timezone

def _import_boto3():
    """Lazy import so --help works before boto3 is installed."""
    try:
        import boto3
        from botocore.exceptions import ClientError, NoCredentialsError
        return boto3, ClientError, NoCredentialsError
    except ImportError:
        print("boto3 is required: pip install boto3", file=sys.stderr)
        sys.exit(1)

# --- Pricing baselines (us-east-1 on-demand, estimates only) ---
# Update these if AWS changes published prices. They are intentionally
# simple and documented, not hidden.
EBS_PRICE_PER_GB_MONTH = {
    "gp3": 0.08,
    "gp2": 0.10,
    "io1": 0.125,
    "io2": 0.125,
    "st1": 0.045,
    "sc1": 0.025,
    "standard": 0.05,
}
SNAPSHOT_PRICE_PER_GB_MONTH = 0.05
EIP_UNASSOCIATED_PER_MONTH = 3.65  # $0.005/hr x 730 hrs
HOURS_PER_MONTH = 730

# A small subset for the starter; v1.2 should fetch this from the
# AWS Price List API instead of hard-coding it.
EC2_ON_DEMAND_HOURLY = {
    "t3.micro": 0.0104,
    "t3.small": 0.0208,
    "t3.medium": 0.0416,
    "t3.large": 0.0832,
    "t3.xlarge": 0.1664,
    "t2.micro": 0.0116,
    "t2.small": 0.023,
    "t2.medium": 0.0464,
    "m5.large": 0.096,
    "m5.xlarge": 0.192,
    "c5.large": 0.085,
    "c5.xlarge": 0.17,
    "r5.large": 0.126,
    "r5.xlarge": 0.252,
}


def parse_args():
    p = argparse.ArgumentParser(description="AWS Waste Finder — read-only FinOps scan")
    p.add_argument("--region", default="us-east-1", help="AWS region to scan (default: us-east-1)")
    p.add_argument("--profile", default=None, help="AWS CLI profile name (optional)")
    p.add_argument("--days", type=int, default=14, help="Lookback window for EC2 CPU, in days (default: 14)")
    p.add_argument("--cpu-threshold", type=float, default=5.0,
                   help="Idle if avg CPU %% is below this (default: 5.0)")
    p.add_argument("--snapshot-age-days", type=int, default=90,
                   help="Flag snapshots older than this many days (default: 90)")
    p.add_argument("--output", default="waste-report.csv", help="Output CSV path")
    return p.parse_args()


def get_clients(region, profile):
    boto3, _, _ = _import_boto3()
    session = boto3.Session(profile_name=profile, region_name=region) if profile else boto3.Session(region_name=region)
    return session.client("ec2"), session.client("cloudwatch")


def avg_cpu_percent(cloudwatch, instance_id, days):
    """Average CPUUtilization over the lookback window, or None if no data."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    try:
        resp = cloudwatch.get_metric_statistics(
            Namespace="AWS/EC2",
            MetricName="CPUUtilization",
            Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            StartTime=start,
            EndTime=end,
            Period=86400,  # 1 day
            Statistics=["Average"],
        )
    except Exception:
        return None
    points = resp.get("Datapoints", [])
    if not points:
        return None
    return sum(p["Average"] for p in points) / len(points)


def find_idle_ec2(ec2, cloudwatch, days, cpu_threshold):
    """Running instances with avg CPU below threshold over the window."""
    findings = []
    paginator = ec2.get_paginator("describe_instances")
    for page in paginator.paginate(Filters=[{"Name": "instance-state-name", "Values": ["running"]}]):
        for reservation in page["Reservations"]:
            for inst in reservation["Instances"]:
                instance_id = inst["InstanceId"]
                avg_cpu = avg_cpu_percent(cloudwatch, instance_id, days)
                if avg_cpu is None or avg_cpu >= cpu_threshold:
                    continue
                instance_type = inst["InstanceType"]
                hourly = EC2_ON_DEMAND_HOURLY.get(instance_type)
                est = round(hourly * HOURS_PER_MONTH, 2) if hourly else None
                findings.append({
                    "category": "idle_ec2",
                    "resource_id": instance_id,
                    "resource_type": instance_type,
                    "detail": f"Avg CPU {avg_cpu:.1f}% over {days}d (threshold <{cpu_threshold}%)",
                    "estimated_monthly_savings_usd": est if est is not None else "",
                    "note": "Estimate uses on-demand rate; lower if covered by Savings Plan / RI. Verify before stopping." if est is not None else "On-demand rate not in price table — look up manually.",
                })
    return findings


def find_unattached_ebs(ec2):
    findings = []
    paginator = ec2.get_paginator("describe_volumes")
    for page in paginator.paginate(Filters=[{"Name": "status", "Values": ["available"]}]):
        for vol in page["Volumes"]:
            size_gb = vol["Size"]
            vol_type = vol["VolumeType"]
            price = EBS_PRICE_PER_GB_MONTH.get(vol_type, 0.08)
            findings.append({
                "category": "unattached_ebs",
                "resource_id": vol["VolumeId"],
                "resource_type": vol_type,
                "detail": f"{size_gb} GB, created {vol['CreateTime'].date()}, no instance attached",
                "estimated_monthly_savings_usd": round(size_gb * price, 2),
                "note": f"At ${price}/GB-mo for {vol_type}. Snapshot before deleting if data may be needed.",
            })
    return findings


def find_old_snapshots(ec2, age_days):
    findings = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=age_days)
    # Images currently in use, so we don't flag snapshots backing an AMI.
    ami_snapshot_ids = set()
    for image in ec2.describe_images(Owners=["self"])["Images"]:
        for mapping in image.get("BlockDeviceMappings", []):
            ebs = mapping.get("Ebs", {})
            if ebs.get("SnapshotId"):
                ami_snapshot_ids.add(ebs["SnapshotId"])

    paginator = ec2.get_paginator("describe_snapshots")
    for page in paginator.paginate(OwnerIds=["self"]):
        for snap in page["Snapshots"]:
            if snap["StartTime"] > cutoff:
                continue
            if snap["SnapshotId"] in ami_snapshot_ids:
                continue
            age = (datetime.now(timezone.utc) - snap["StartTime"]).days
            findings.append({
                "category": "old_snapshot",
                "resource_id": snap["SnapshotId"],
                "resource_type": "snapshot",
                "detail": f"{snap['VolumeSize']} GB, {age} days old, not backing a current AMI",
                "estimated_monthly_savings_usd": round(snap["VolumeSize"] * SNAPSHOT_PRICE_PER_GB_MONTH, 2),
                "note": "Verify no restore need before deleting. Age threshold is configurable with --snapshot-age-days.",
            })
    return findings


def find_unassociated_eips(ec2):
    findings = []
    for addr in ec2.describe_addresses()["Addresses"]:
        if addr.get("InstanceId") or addr.get("AssociationId"):
            continue
        findings.append({
            "category": "unassociated_eip",
            "resource_id": addr.get("AllocationId", addr["PublicIp"]),
            "resource_type": "elastic_ip",
            "detail": f"Public IP {addr['PublicIp']}, allocated but not associated",
            "estimated_monthly_savings_usd": EIP_UNASSOCIATED_PER_MONTH,
            "note": "Releasing frees the IP. Check nothing references it first.",
        })
    return findings


def write_csv(findings, output_path):
    fieldnames = ["category", "resource_id", "resource_type", "detail",
                  "estimated_monthly_savings_usd", "note"]
    # Sort by savings, highest first. Unknown savings go last.
    def sort_key(f):
        v = f["estimated_monthly_savings_usd"]
        return -(v if isinstance(v, (int, float)) else 0)
    findings.sort(key=sort_key)
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(findings)
    return findings


def main():
    args = parse_args()
    _, ClientError, NoCredentialsError = _import_boto3()
    try:
        ec2, cloudwatch = get_clients(args.region, args.profile)
        # Fail fast if credentials / region are wrong.
        ec2.describe_regions(RegionNames=[args.region])
    except NoCredentialsError:
        print("No AWS credentials found. Run `aws configure` or set an AWS profile.", file=sys.stderr)
        sys.exit(1)
    except ClientError as e:
        print(f"AWS error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Scanning {args.region} (CPU window: {args.days}d, threshold: <{args.cpu_threshold}%)...")
    findings = []
    findings += find_idle_ec2(ec2, cloudwatch, args.days, args.cpu_threshold)
    findings += find_unattached_ebs(ec2)
    findings += find_old_snapshots(ec2, args.snapshot_age_days)
    findings += find_unassociated_eips(ec2)

    write_csv(findings, args.output)

    total = sum(f["estimated_monthly_savings_usd"] for f in findings
                if isinstance(f["estimated_monthly_savings_usd"], (int, float)))
    print(f"\nFound {len(findings)} items. Estimated total: ${total:,.2f}/month (estimates, not a bill)")
    print(f"Full report: {args.output}\n")
    print("Top 5 by estimated savings:")
    for f in findings[:5]:
        print(f"  - {f['category']}: {f['resource_id']} — ${f['estimated_monthly_savings_usd']}/mo — {f['detail']}")
    if not findings:
        print("  (none found — nice, or check the region / lookback window)")
    print("\nRead-only scan complete. Nothing was stopped, deleted, or modified.")


if __name__ == "__main__":
    main()
