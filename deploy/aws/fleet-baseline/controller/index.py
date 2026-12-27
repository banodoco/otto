import base64, hashlib, json
import os, re, time, uuid
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, BotoCoreError

template = os.environ["TEMPLATE"]
config = Config(connect_timeout=3, read_timeout=8, retries={"total_max_attempts": 2})
ec2 = boto3.client("ec2", config=config)
document, bucket = os.environ["DOCUMENT"], os.environ["BUCKET"]
document_v2 = os.environ["DOCUMENT_V2"]
ssm = boto3.client("ssm", config=config.merge(Config(retries={"total_max_attempts": 1})))
s3 = boto3.client("s3", config=config.merge(Config(signature_version="s3v4")))
table = boto3.resource("dynamodb", config=config).Table(os.environ["TABLE"])
tags = {"OmpFleet": "astrid", "aws:ec2launchtemplate:id": template,
        "aws:ec2launchtemplate:version": "1"}
kinds = ("t3.small", "t3.medium", "t3.large", "t3.xlarge", "t3.2xlarge")
fields = {"list": set(), "launch": {"name", "instance_type"}, "status": {"instance_id"},
          "start": {"instance_id"}, "stop": {"instance_id"}, "terminate": {"instance_id", "confirm"}}


fields.update(ready={"instance_id"},
              run={"instance_id", "job_id", "model", "workspace", "tools", "minutes", "prompt"},
              result={"instance_id", "command_id", "job_id"},
              messages={"job_id"}, outputs={"job_id"},
              extend={"instance_id", "minutes"})
optionals = {"launch": {"owner"}, "run": {"owner"}, "extend": {"owner"}}


class Refused(Exception):
    pass


def validate(event):
    if not isinstance(event, dict):
        raise Refused("Expected a JSON object with string fields")
    for key, value in list(event.items()):
        if key == "minutes" and isinstance(value, int) and not isinstance(value, bool):
            event[key] = str(value)
    if not all(isinstance(v, str) for v in event.values()):
        raise Refused("Expected a JSON object with string fields")
    op = event.get("action")
    if op not in fields or set(event) - optionals.get(op, set()) != fields[op] | {"action"}:
        raise Refused("Unknown action or incorrect fields")
    if op == "launch":
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", event["name"]) or event["instance_type"] not in kinds:
            raise Refused("Invalid name or instance type")
    if "owner" in event and not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", event["owner"]):
        raise Refused("Invalid owner")
    if op == "extend" and (not re.fullmatch(r"[0-9]{1,3}", event["minutes"])
                           or not 10 <= int(event["minutes"]) <= 480):
        raise Refused("Invalid minutes")
    if "instance_id" in event and not re.fullmatch("i-[0-9a-f]{17}", event["instance_id"]):
        raise Refused("Invalid instance ID")
    if op == "terminate" and event["confirm"] != event["instance_id"]:
        raise Refused("Confirmation must exactly match the instance ID")
    if "job_id" in event and not re.fullmatch("[a-f0-9]{32}", event["job_id"]):
        raise Refused("Invalid job ID")
    if op == "result" and not re.fullmatch("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", event["command_id"]):
        raise Refused("Invalid command ID")
    if op == "run":
        model, prompt = event["model"], event["prompt"]
        if (not re.fullmatch(r"@[A-Za-z0-9_-]{1,80}|[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,159}", model)
                or ".." in model or "//" in model or not prompt.strip() or "\0" in prompt
                or re.search(r"[\ud800-\udfff]", prompt) or len(prompt.encode()) > 3000
                or event["tools"] not in ("off", "on") or event["workspace"] not in ("home", "astrid")
                or not re.fullmatch("[1-9][0-9]|1[01][0-9]|120", event["minutes"])):
            raise Refused("Invalid run settings or prompt")
    return op


def online(iid):
    info = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": [iid]}])
    return any(i["InstanceId"] == iid and i["PingStatus"] == "Online"
               for i in info["InstanceInformationList"])


def load_job(jid):
    return table.get_item(Key={"key": "job#" + jid}, ConsistentRead=True).get("Item")


def submit(e):
    iid, jid = e["instance_id"], e["job_id"]
    signature = hashlib.sha256(json.dumps(e, sort_keys=True).encode()).hexdigest()
    row = load_job(jid)
    if row:
        if row.get("digest") != signature or row.get("instance_id") != iid:
            raise Refused("Job ID already reserved for another request")
        if not row.get("command_id"):
            raise Refused("Unconfirmed submission. Check with administrator before retrying")
    else:
        if not online(iid):
            raise Refused("SSM not online. Retry shortly")
        row = dict(key="job#" + jid, instance_id=iid, digest=signature)
        table.put_item(Item=row, ConditionExpression="attribute_not_exists(#k)",
                       ExpressionAttributeNames={"#k": "key"})
        params = dict(Job=[jid], Model=[e["model"]], Workspace=[e["workspace"]],
                      Tools=[e["tools"]], Minutes=[e["minutes"]],
                      Payload=[base64.b64encode(e["prompt"].encode()).decode("ascii")])
        # Do not retry SendCommand on ambiguous failures. A retry could run the job twice.
        try:
            sent = ssm.send_command(DocumentName=document_v2, DocumentVersion="1", InstanceIds=[iid],
                                    Parameters=params, TimeoutSeconds=90)
        except ClientError as err:
            if err.response["Error"]["Code"] in ("InvalidInstanceId", "InvalidParameters",
                    "InvalidDocument", "InvalidDocumentVersion", "AccessDeniedException"):
                table.delete_item(Key={"key": row["key"]})
            raise
        row["command_id"] = sent["Command"]["CommandId"]
        table.put_item(Item=row)
    return dict(instance_id=iid, job_id=jid, command_id=row["command_id"], status="Pending")


def clean(value, size=6000):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", value)
    if re.search(r"(?i)BEGIN [\w ]*PRIVATE KEY|END [\w ]*PRIVATE KEY|X-Amz-(Signature|Credential|Security-Token)"
                 r"|(?:AKIA|ASIA)[A-Z0-9]{16}|(?:sk-|gh[pousr]_|github_pat_|AIza|ya29\.|ABSK)[\w./+=-]{12,}"
                 r"|(?:authorization|bearer|password|secret|access[_-]?key|api[_-]?key|token)[\s\"':=]+[\w./+=-]{8,}"
                 r"|[A-Za-z0-9_+=/-]{80,}", text):
        return "[Sensitive output withheld]"
    return text.encode("utf-8", "ignore")[-size:].decode("utf-8", "ignore")


def result(e):
    iid, cid, jid = e["instance_id"], e["command_id"], e["job_id"]
    row = load_job(jid)
    if not row or row.get("instance_id") != iid or row.get("command_id") != cid:
        raise Refused("Unknown job or command")
    answer = dict(instance_id=iid, job_id=jid, command_id=cid, status="Pending")
    try:
        job = ssm.get_command_invocation(CommandId=cid, InstanceId=iid, PluginName="RunJob")
    except ClientError as err:
        if err.response["Error"]["Code"] == "InvocationDoesNotExist":
            return answer
        raise
    if (job["DocumentName"] not in (document, document_v2) or job.get("DocumentVersion") != "1"
            or job["InstanceId"] != iid or job["CommandId"] != cid):
        raise Refused("Unexpected invocation")
    answer["status"] = job["Status"]
    if job["Status"] in ("Success", "Failed", "TimedOut", "Cancelled"):
        answer["exit_code"] = job.get("ResponseCode", -1)
        if job["Status"] == "Success" and answer["exit_code"] == 0:
            answer["stdout"] = clean(job.get("StandardOutputContent", ""))
        else:
            answer["error_code"] = "timeout" if answer["exit_code"] == 124 or job["Status"] == "TimedOut" else "job_failed"
    return answer


def artifacts(op, jid):
    if not (load_job(jid) or {}).get("command_id"):
        raise Refused("Unknown job")
    prefix = "workspace/jobs/" + jid + "/"
    if op == "outputs":
        files = []
        page = s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=51)
        for obj in page.get("Contents", []):
            key = obj["Key"]
            name = key.removeprefix(prefix)
            if (not key.startswith(prefix) or name == "messages.jsonl" or len(name.encode()) > 500
                    or any(s in ("", ".", "..") or s.startswith(".") for s in name.split("/"))
                    or re.search(r"[\x00-\x1f\x7f\\]", name) or clean(name) != name):
                continue
            url = s3.generate_presigned_url("get_object", Params=dict(
                Bucket=bucket, Key=key, ResponseContentDisposition="attachment"), ExpiresIn=900)
            files.append(dict(name=name, size=obj["Size"], url=url))
            if len(files) == 50:
                break
        return dict(files=files)
    try:
        data = s3.get_object(Bucket=bucket, Key=prefix + "messages.jsonl", Range="bytes=-65536")
    except ClientError as err:
        code = err.response["Error"]["Code"]
        if code in ("NoSuchKey", "InvalidRange"):
            return dict(messages=[])
        # With prefix-only ListBucket rights, a missing object can return 403.
        if code == "AccessDenied":
            key = prefix + "messages.jsonl"
            listed = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
            if not any(obj["Key"] == key for obj in listed.get("Contents", [])):
                return dict(messages=[])
        raise
    messages = []
    for line in data["Body"].read().splitlines()[-20:]:
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if (isinstance(msg, dict) and msg.get("role") in ("assistant", "status")
                and isinstance(msg.get("text"), str) and isinstance(msg.get("time"), str)
                and re.fullmatch(r"[0-9TZ.:+-]{10,40}", msg["time"])):
            messages.append(dict(time=msg["time"], role=msg["role"], text=clean(msg["text"], 3000)))
    return dict(messages=messages)


def inventory():
    filters = [{"Name": "tag:" + k, "Values": [v]} for k, v in tags.items()]
    for page in ec2.get_paginator("describe_instances").paginate(Filters=filters):
        for reservation in page["Reservations"]:
            for inst in reservation["Instances"]:
                actual = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
                if all(actual.get(k) == v for k, v in tags.items()):
                    yield inst


def save(hosts):
    table.put_item(Item={"key": "inventory", "hosts": hosts})


def view(name, host, state):
    answer = {"name": name, "instance_id": host.get("id"), "instance_type": host["type"], "state": state}
    if host.get("owner"):
        answer["owner"] = host["owner"]
    if host.get("lease_until"):
        answer["lease_until"] = int(host["lease_until"])
    return answer


def dispatch(op, e):
    if op in ("outputs", "messages"):
        return artifacts(op, e["job_id"])
    # Strongly consistent reservations count even while EC2 visibility lags.
    hosts = table.get_item(Key={"key": "inventory"}, ConsistentRead=True).get("Item", {}).get("hosts", {})
    visible = {}
    count = 0
    dirty = False
    for i in inventory():
        state = i["State"]["Name"]
        if state not in ("terminated", "shutting-down"):
            count += 1
        for name, h in list(hosts.items()):
            if i.get("ClientToken") != h["token"] or i["InstanceId"] != h.get("id", i["InstanceId"]):
                continue
            if state in ("terminated", "shutting-down"):
                del hosts[name]
                dirty = True
            elif i["InstanceType"] == h["type"]:
                if "id" not in h:
                    h["id"] = i["InstanceId"]
                    dirty = True
                visible[name] = state
    if dirty:
        save(hosts)
    if op == "list":
        return {"instances": [view(n, h, visible.get(n, "unconfirmed")) for n, h in sorted(hosts.items())]}
    if op == "launch":
        name, kind = e["name"], e["instance_type"]
        fresh = name not in hosts
        if name in hosts:
            h = hosts[name]
            if h["type"] != kind:
                raise Refused("This name is reserved for a different type")
            if "id" in h:
                return {"instance": view(name, h, visible.get(name, "unconfirmed")), "existing": True}
            if int(time.time()) - int(h["created"]) > 3600:
                raise Refused("Unresolved launch over one hour old. Ask the administrator to reconcile it")
        else:
            if count + len(hosts) - len(visible) >= 50:
                raise Refused("Fifty slots in use, including stopped and unconfirmed machines")
            h = {"token": uuid.uuid4().hex, "type": kind, "created": int(time.time()),
                 "lease_until": int(time.time()) + 7200}
            if e.get("owner"):
                h["owner"] = e["owner"]
            hosts[name] = h
            save(hosts)
        try:
            inst = ec2.run_instances(
                LaunchTemplate={"LaunchTemplateId": template, "Version": "1"},
                MinCount=1, MaxCount=1, ClientToken=h["token"], InstanceType=kind,
                TagSpecifications=[{"ResourceType": "instance", "Tags": [
                    {"Key": "Name", "Value": name}, {"Key": "OmpFleet", "Value": "astrid"}]}]
            )["Instances"][0]
        except ClientError as err:
            # Release only a fresh, definitively rejected request. Unknown outcomes
            # retain the same token so a retry cannot launch a second instance.
            meta = err.response.get("ResponseMetadata", {})
            code = err.response["Error"]["Code"]
            if (meta.get("HTTPStatusCode") in (400, 403) and meta.get("RetryAttempts") == 0
                    and code in ("UnauthorizedOperation", "InvalidParameterValue", "VcpuLimitExceeded",
                                 "InsufficientInstanceCapacity", "InstanceLimitExceeded", "OptInRequired")
                    and fresh):
                del hosts[name]
                save(hosts)
            raise
        h["id"] = inst["InstanceId"]
        save(hosts)
        return {"instance": view(name, h, inst["State"]["Name"])}
    iid = e["instance_id"]
    for name, state in visible.items():
        h = hosts[name]
        if h["id"] != iid:
            continue
        if op == "ready":
            return dict(instance_id=iid, ready=state == "running" and online(iid))
        if op == "run":
            if state != "running":
                raise Refused("Instance must be running")
            h["lease_until"] = min(max(int(h.get("lease_until") or 0),
                                       int(time.time()) + int(e["minutes"]) * 60 + 900),
                                   int(time.time()) + 86400)
            if e.get("owner"):
                h["owner"] = e["owner"]
            save(hosts)
            return submit(e)
        if op == "extend":
            if state != "running":
                raise Refused("Instance must be running")
            h["lease_until"] = min(max(int(h.get("lease_until") or 0),
                                       int(time.time()) + int(e["minutes"]) * 60),
                                   int(time.time()) + 86400)
            if e.get("owner"):
                h["owner"] = e["owner"]
            save(hosts)
            return {"instance": view(name, h, state)}
        if op == "result":
            return result(e)
        if op == "start" and state == "stopped":
            state = ec2.start_instances(InstanceIds=[iid])["StartingInstances"][0]["CurrentState"]["Name"]
            h["lease_until"] = int(time.time()) + 7200
            save(hosts)
        elif op == "stop" and state == "running":
            state = ec2.stop_instances(InstanceIds=[iid])["StoppingInstances"][0]["CurrentState"]["Name"]
        elif op == "terminate":
            state = ec2.terminate_instances(InstanceIds=[iid])["TerminatingInstances"][0]["CurrentState"]["Name"]
            if state in ("terminated", "shutting-down"):
                del hosts[name]
                save(hosts)
        elif (op == "start" and state not in ("pending", "running")) or (op == "stop" and state not in ("stopping", "stopped")):
            raise Refused("Wait for the current state transition before retrying")
        return {"instance": view(name, h, state)}
    raise Refused("Instance not visible in this fleet. Check list and retry after EC2 propagation")


def handler(event, context):
    try:
        op = validate(event)
        # 90 seconds exceeds the 45-second Lambda timeout. An abandoned lock
        # expires automatically, including on accounts without reserved concurrency.
        now = int(time.time())
        table.put_item(Item={"key": "lock", "until": now + 90},
                       ConditionExpression="attribute_not_exists(#k) OR #t < :now",
                       ExpressionAttributeNames={"#k": "key", "#t": "until"},
                       ExpressionAttributeValues={":now": now})
        try:
            return {"ok": True, **dispatch(op, event)}
        finally:
            table.delete_item(Key={"key": "lock"})
    except Refused as err:
        return {"ok": False, "error": str(err)}
    except ClientError as err:
        code = err.response["Error"]["Code"]
        if code == "ConditionalCheckFailedException":
            code = "Fleet busy. Retry shortly"
        return {"ok": False, "error": code}
    except BotoCoreError:
        return {"ok": False, "error": "AWS connection error. Check list before retrying"}
