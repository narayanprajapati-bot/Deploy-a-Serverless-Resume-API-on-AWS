"""Resume API - AWS Lambda handler.

Serves resume data stored in DynamoDB through API Gateway (REST, Lambda proxy).

Routes (all GET, API key required):
    /resume              full resume
    /resume/personal     personal information
    /resume/experience   work experience (newest first)
    /resume/education    education (newest first)
    /resume/skills       skills grouped by category
"""
import json
import logging
import os
from decimal import Decimal
from functools import lru_cache

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Maps an API Gateway resource path to (DynamoDB partition key, newest-first?).
SECTIONS = {
    "/resume/personal": ("PERSONAL", False),
    "/resume/experience": ("EXPERIENCE", True),
    "/resume/education": ("EDUCATION", True),
    "/resume/skills": ("SKILLS", False),
}
KEY_ATTRIBUTES = ("section", "sk")  # internal keys, never exposed to clients

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Cache-Control": "max-age=300",
}


@lru_cache(maxsize=1)
def get_table():
    """Create the DynamoDB table handle once per container (warm-start reuse)."""
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _json_default(value):
    """DynamoDB returns numbers as Decimal, which json cannot serialise."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Unserialisable type: {type(value)}")


def response(status, body):
    return {
        "statusCode": status,
        "headers": HEADERS,
        "body": json.dumps(body, default=_json_default),
    }


def fetch_section(section, newest_first=False):
    """Return every item of one section, following pagination."""
    items, kwargs = [], {
        "KeyConditionExpression": Key("section").eq(section),
        "ScanIndexForward": not newest_first,
    }
    while True:
        result = get_table().query(**kwargs)
        items.extend(result["Items"])
        if "LastEvaluatedKey" not in result:
            break
        kwargs["ExclusiveStartKey"] = result["LastEvaluatedKey"]
    return [{k: v for k, v in item.items() if k not in KEY_ATTRIBUTES} for item in items]


def get_section(path):
    section, newest_first = SECTIONS[path]
    items = fetch_section(section, newest_first)
    # Personal information is a single record, so return an object, not a list.
    if path == "/resume/personal":
        return items[0] if items else {}
    return items


def get_full_resume():
    return {path.rsplit("/", 1)[-1]: get_section(path) for path in SECTIONS}


def lambda_handler(event, context):
    path = (event.get("resource") or event.get("path") or "").rstrip("/")
    logger.info("Request %s %s", event.get("httpMethod"), path)
    try:
        if path == "/resume":
            return response(200, get_full_resume())
        if path in SECTIONS:
            return response(200, get_section(path))
        return response(404, {"message": f"Route not found: {path}"})
    except Exception:  # noqa: BLE001 - never leak internals to the client
        logger.exception("Unhandled error")
        return response(500, {"message": "Internal server error"})
