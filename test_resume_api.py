"""Unit tests for the Resume API and the seed loader (no AWS access needed)."""
import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src" / "api"), str(ROOT / "src" / "seed")]
os.environ.setdefault("TABLE_NAME", "test-table")

try:  # use real boto3 when installed, otherwise a tiny stand-in
    import boto3  # noqa: F401
except ImportError:
    class _Key:
        def __init__(self, name): self.name = name
        def eq(self, value): self.value = value; return self
    boto3 = types.ModuleType("boto3")
    boto3.resource = lambda *a, **k: None
    conditions = types.ModuleType("boto3.dynamodb.conditions")
    conditions.Key = _Key
    sys.modules.update({"boto3": boto3, "boto3.dynamodb": types.ModuleType("boto3.dynamodb"),
                        "boto3.dynamodb.conditions": conditions})

import app  # noqa: E402
import seed  # noqa: E402


def _cond_value(cond):
    """Extract the partition-key value from a real or stand-in Key condition."""
    return cond.value if hasattr(cond, "value") else cond.get_expression()["values"][1]


class FakeTable:
    """In-memory table that mimics query(), scan() and batch_writer()."""
    def __init__(self, items=(), page_size=100):
        self.items, self.page_size = list(items), page_size

    def query(self, KeyConditionExpression, ScanIndexForward=True, ExclusiveStartKey=None):
        rows = sorted((i for i in self.items if i["section"] == _cond_value(KeyConditionExpression)),
                      key=lambda i: i["sk"], reverse=not ScanIndexForward)
        start = int(ExclusiveStartKey["offset"]) if ExclusiveStartKey else 0
        page = rows[start:start + self.page_size]
        out = {"Items": page}
        if start + self.page_size < len(rows):
            out["LastEvaluatedKey"] = {"offset": start + self.page_size}
        return out

    def scan(self, **_):
        return {"Items": [{"section": i["section"], "sk": i["sk"]} for i in self.items]}

    def batch_writer(self):
        table = self
        class _Batch:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def put_item(self, Item): table.items.append(Item)
            def delete_item(self, Key):
                table.items[:] = [i for i in table.items if (i["section"], i["sk"]) != (Key["section"], Key["sk"])]
        return _Batch()


RESUME = json.loads((ROOT / "src" / "seed" / "resume.json").read_text(), parse_float=Decimal)


def seeded_table(**kw):
    return FakeTable(seed.build_items(RESUME), **kw)


def call(path, table=None):
    app.get_table = lambda: table or seeded_table()
    return app.lambda_handler({"resource": path, "httpMethod": "GET"}, None)


class ApiTests(unittest.TestCase):
    def test_personal_returns_object_without_internal_keys(self):
        r = call("/resume/personal"); body = json.loads(r["body"])
        self.assertEqual(r["statusCode"], 200)
        self.assertEqual(body["name"], RESUME["personal"]["name"])
        self.assertNotIn("sk", body); self.assertNotIn("section", body)

    def test_experience_is_newest_first(self):
        body = json.loads(call("/resume/experience")["body"])
        self.assertEqual([e["startDate"] for e in body], ["2024-07", "2023-06"])

    def test_education_and_skills(self):
        self.assertEqual(len(json.loads(call("/resume/education")["body"])), 2)
        skills = json.loads(call("/resume/skills")["body"])
        self.assertEqual([s["category"] for s in skills], ["Cloud", "Infrastructure as Code", "Programming"])

    def test_full_resume_has_all_sections(self):
        body = json.loads(call("/resume")["body"])
        self.assertEqual(set(body), {"personal", "experience", "education", "skills"})

    def test_pagination_is_followed(self):
        r = call("/resume/skills", seeded_table(page_size=1))
        self.assertEqual(len(json.loads(r["body"])), 3)

    def test_unknown_route_404(self):
        self.assertEqual(call("/resume/hobbies")["statusCode"], 404)

    def test_errors_return_500_without_details(self):
        class Broken(FakeTable):
            def query(self, **kw): raise RuntimeError("secret table detail")
        r = call("/resume/skills", Broken())
        self.assertEqual(r["statusCode"], 500); self.assertNotIn("secret", r["body"])

    def test_decimal_serialisation_and_headers(self):
        self.assertEqual(json.loads(json.dumps({"n": Decimal("3")}, default=app._json_default)), {"n": 3})
        self.assertEqual(json.loads(json.dumps({"n": Decimal("3.5")}, default=app._json_default)), {"n": 3.5})
        self.assertEqual(call("/resume/skills")["headers"]["Content-Type"], "application/json")


class SeedTests(unittest.TestCase):
    def test_build_items_counts_and_unique_keys(self):
        items = seed.build_items(RESUME)
        self.assertEqual(len(items), 1 + 2 + 2 + 3)
        self.assertEqual(len({(i["section"], i["sk"]) for i in items}), len(items))

    def test_load_resume_replaces_stale_items(self):
        table = FakeTable([{"section": "SKILLS", "sk": "Old", "category": "Old", "items": []}])
        self.assertEqual(seed.load_resume(table), 8)
        self.assertNotIn("Old", [i["sk"] for i in table.items])


if __name__ == "__main__":
    unittest.main(verbosity=2)
