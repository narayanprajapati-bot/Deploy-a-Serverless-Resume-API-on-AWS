"""Seed Lambda - loads resume.json into DynamoDB.

Runs as a CloudFormation custom resource: on Create/Update it (re)loads the
data from the bundled resume.json file, on Delete it does nothing because the
table itself is removed with the stack.
"""
import json
import logging
import os
import urllib.request
from decimal import Decimal
from pathlib import Path

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DATA_FILE = Path(__file__).with_name("resume.json")


def build_items(resume):
    """Convert resume.json into DynamoDB items (partition key + sort key)."""
    items = [{"section": "PERSONAL", "sk": "profile", **resume["personal"]}]
    items += [
        {"section": "EXPERIENCE", "sk": f"{e['startDate']}#{e['company']}", **e}
        for e in resume["experience"]
    ]
    items += [
        {"section": "EDUCATION", "sk": f"{e['startDate']}#{e['institution']}", **e}
        for e in resume["education"]
    ]
    items += [{"section": "SKILLS", "sk": s["category"], **s} for s in resume["skills"]]
    return items


def load_resume(table):
    """Replace the table contents with the items built from resume.json."""
    # parse_float=Decimal because DynamoDB does not accept Python floats.
    resume = json.loads(DATA_FILE.read_text(encoding="utf-8"), parse_float=Decimal)
    items = build_items(resume)
    stale = table.scan(
        ProjectionExpression="#s, sk", ExpressionAttributeNames={"#s": "section"}
    )["Items"]
    with table.batch_writer() as batch:
        for old in stale:  # clear stale items so removed entries disappear
            batch.delete_item(Key={"section": old["section"], "sk": old["sk"]})
        for item in items:
            batch.put_item(Item=item)
    return len(items)


def send_response(event, context, status, reason="", data=None):
    """Reply to CloudFormation; without this the stack hangs for an hour."""
    body = json.dumps({
        "Status": status,
        "Reason": reason or f"See CloudWatch log stream {context.log_stream_name}",
        "PhysicalResourceId": event.get("PhysicalResourceId") or "ResumeSeed",
        "StackId": event["StackId"],
        "RequestId": event["RequestId"],
        "LogicalResourceId": event["LogicalResourceId"],
        "Data": data or {},
    }).encode("utf-8")
    request = urllib.request.Request(
        event["ResponseURL"], data=body, method="PUT", headers={"Content-Type": ""}
    )
    urllib.request.urlopen(request, timeout=10)


def lambda_handler(event, context):
    logger.info("Request type: %s", event["RequestType"])
    try:
        if event["RequestType"] in ("Create", "Update"):
            table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
            count = load_resume(table)
            send_response(event, context, "SUCCESS", data={"ItemsLoaded": count})
        else:
            send_response(event, context, "SUCCESS")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Seeding failed")
        send_response(event, context, "FAILED", reason=str(exc))
