"""Storage. STORE=file (default, no setup) or STORE=dynamo (DynamoDB Local / real Amazon DynamoDB).
Every item is saved as one JSON document under an `id` key, in three tables: users, members, checkins."""
import json
import os
import threading
from pathlib import Path

TABLES = ("users", "members", "checkins")
LOCK = threading.RLock()   # one lock around every read-modify-write (API thread, bot thread, scheduler thread)


class FileStore:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            self._write({t: {} for t in TABLES})

    def _read(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data):
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def put(self, table, key, item):
        with LOCK:
            d = self._read()
            d.setdefault(table, {})[key] = item
            self._write(d)

    def get(self, table, key):
        with LOCK:
            return self._read().get(table, {}).get(key)

    def all(self, table):
        with LOCK:
            return list(self._read().get(table, {}).values())

    def delete(self, table, key):
        with LOCK:
            d = self._read()
            d.get(table, {}).pop(key, None)
            self._write(d)


class DynamoStore:
    def __init__(self):
        import boto3
        kw = {"region_name": os.getenv("AWS_REGION", "ap-south-1")}
        if os.getenv("AWS_ENDPOINT_URL"):
            kw["endpoint_url"] = os.getenv("AWS_ENDPOINT_URL")   # e.g. http://localhost:8000 for DynamoDB Local
        self.ddb = boto3.resource("dynamodb", **kw)
        self.prefix = os.getenv("TABLE_PREFIX", "sone_")
        self.ensure_tables()

    def ensure_tables(self):
        existing = set(self.ddb.meta.client.list_tables()["TableNames"])
        for name in TABLES:
            full = self.prefix + name
            if full not in existing:
                self.ddb.create_table(
                    TableName=full,
                    KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                    AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
                    BillingMode="PAY_PER_REQUEST",
                ).wait_until_exists()

    def _t(self, table):
        return self.ddb.Table(self.prefix + table)

    def put(self, table, key, item):
        self._t(table).put_item(Item={"id": key, "doc": json.dumps(item, ensure_ascii=False)})

    def get(self, table, key):
        it = self._t(table).get_item(Key={"id": key}).get("Item")
        return json.loads(it["doc"]) if it else None

    def all(self, table):
        t = self._t(table)
        resp = t.scan()
        items = list(resp["Items"])
        while "LastEvaluatedKey" in resp:
            resp = t.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items += resp["Items"]
        return [json.loads(i["doc"]) for i in items]

    def delete(self, table, key):
        self._t(table).delete_item(Key={"id": key})


_store = None


def get_store():
    global _store
    if _store is None:
        if os.getenv("STORE", "file").lower() == "dynamo":
            _store = DynamoStore()
        else:
            _store = FileStore(os.getenv("FILE_STORE_PATH", "data.json"))
    return _store


def publish_alert(subject, message):
    """Optional: send RED alerts to an Amazon SNS topic (email). Off unless SNS_ENABLED=true."""
    if os.getenv("SNS_ENABLED", "false").lower() != "true":
        return False
    try:
        import boto3
        kw = {"region_name": os.getenv("AWS_REGION", "ap-south-1")}
        if os.getenv("AWS_ENDPOINT_URL_SNS") or os.getenv("AWS_ENDPOINT_URL"):
            kw["endpoint_url"] = os.getenv("AWS_ENDPOINT_URL_SNS") or os.getenv("AWS_ENDPOINT_URL")
        sns = boto3.client("sns", **kw)
        arn = os.getenv("ALERT_TOPIC_ARN") or sns.create_topic(Name="sone-se-pehle-alerts")["TopicArn"]
        sns.publish(TopicArn=arn, Subject=subject[:99], Message=message)
        return True
    except Exception as e:
        print("sns error:", e)
        return False
