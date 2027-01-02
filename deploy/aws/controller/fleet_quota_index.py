# Fleet Controller Lambda for the machine-quota cutover.
#
# This is ``deploy/aws/fleet-baseline/controller/index.py`` (the live source) with
# ``fleet-result.patch`` applied, plus the quota additions marked "quota:". Every
# action the live function serves behaves as before. A ``launch`` that carries no
# ``client_token`` takes exactly the old path. Deploy it with ``deploy_fleet_lambda.py``.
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
              result={"instance_id", "job_id"},
              messages={"job_id"}, outputs={"job_id"},
              extend={"instance_id", "minutes"})
fields.update(describe_by_token={"client_token"}, reconcile_storage={"instance_id"})
optionals = {"launch": {"owner", "client_token", "allocation_id", "writer_generation"},
             "run": {"owner"}, "extend": {"owner"}, "result": {"command_id"}}

# quota: durable history, so a terminated host is never forgotten once EC2 purges it.
HISTORY = "quota-history/"
ROOT_GIB = 50  # HostTemplate v1 root disk. Used only when no volume can be read.
ENDING = ("terminating", "shutting-down", "terminated")


class Refused(Exception):
    pass


def validate(event):
    if not isinstance(event, dict):
        raise Refused("Expected a JSON object with string fields")
    for key, value in list(event.items()):
        if key in ("minutes", "writer_generation") and isinstance(value, int) and not isinstance(value, bool):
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
    if "client_token" in event and not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", event["client_token"]):
        raise Refused("Invalid client token")
    if "allocation_id" in event and not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", event["allocation_id"]):
        raise Refused("Invalid allocation ID")
    if "writer_generation" in event and not re.fullmatch(r"[0-9]{1,9}", event["writer_generation"]):
        raise Refused("Invalid writer generation")
    if op == "launch" and "client_token" not in event and {"allocation_id", "writer_generation"} & set(event):
        raise Refused("allocation_id and writer_generation need a client_token")
    if op == "extend" and (not re.fullmatch(r"[0-9]{1,3}", event["minutes"])
                           or not 10 <= int(event["minutes"]) <= 480):
        raise Refused("Invalid minutes")
    if "instance_id" in event and not re.fullmatch("i-[0-9a-f]{17}", event["instance_id"]):
        raise Refused("Invalid instance ID")
    if op == "terminate" and event["confirm"] != event["instance_id"]:
        raise Refused("Confirmation must exactly match the instance ID")
    if "job_id" in event and not re.fullmatch("[a-f0-9]{32}", event["job_id"]):
        raise Refused("Invalid job ID")
    if "command_id" in event and not re.fullmatch("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", event["command_id"]):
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


def receipt(stdout):
    """The bounded, safe fields of the job's last ``OMP_JOB_RECEIPT`` line, or None.

    Read from the raw output before ``clean`` trims or withholds it, on every terminal
    state: a failed job returns no stdout, but its receipt still names why it failed.
    """
    for line in reversed(stdout.splitlines()):
        if not line.startswith("OMP_JOB_RECEIPT "):
            continue
        try:
            raw = json.loads(line[16:])
        except ValueError:
            return None
        if not isinstance(raw, dict):
            return None

        def count(value, high=10**9):
            return value if type(value) is int and 0 <= value <= high else None

        files = raw.get("artifacts") if isinstance(raw.get("artifacts"), dict) else {}
        names = files.get("names") if isinstance(files.get("names"), list) else []
        out = dict(
            exit_code=count(raw.get("exit"), 255),
            outcome=raw.get("outcome") if raw.get("outcome") in (
                "ok", "failed", "timeout", "budget", "invalid", "error") else None,
            budget_s=count(raw.get("budget_seconds")), elapsed_s=count(raw.get("elapsed_seconds")),
            stderr_tail=clean(raw["stderr"], 1500) if isinstance(raw.get("stderr"), str) else None,
            artifacts=dict(count=count(files.get("count")), bytes=count(files.get("bytes")),
                           names=[clean(n, 200) for n in names[:10] if isinstance(n, str)]) if files else None)
        return out
    return None


def result(e):
    iid, jid = e["instance_id"], e["job_id"]
    row = load_job(jid)
    lookup = "command_id" not in e
    if lookup and row is None:
        return dict(instance_id=iid, job_id=jid, command_id=None, lookup="absent")
    if not row or row.get("instance_id") != iid:
        raise Refused("Unknown job or command")
    cid = row.get("command_id")
    if lookup and not cid:
        return dict(instance_id=iid, job_id=jid, command_id=None, lookup="unconfirmed")
    if not lookup and e["command_id"] != cid:
        raise Refused("Unknown job or command")
    answer = dict(instance_id=iid, job_id=jid, command_id=cid, status="Pending")
    if lookup:
        answer["lookup"] = "in_progress"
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
        if lookup:
            answer["lookup"] = "terminal"
        answer["exit_code"] = job.get("ResponseCode", -1)
        raw_stdout = job.get("StandardOutputContent", "")
        found = receipt(raw_stdout)
        if found is not None:
            answer["receipt"] = found
        if job["Status"] == "Success" and answer["exit_code"] == 0:
            answer["stdout"] = clean(raw_stdout)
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
    if host.get("client_token"):
        answer["client_token"] = host["client_token"]
        for key in ("allocation_id", "writer_generation", "storage_gib"):
            if host.get(key) is not None:
                answer[key] = host[key] if key == "allocation_id" else int(host[key])
    return answer


# quota: history, lookup and storage helpers -------------------------------------------------

def token_key(token):
    return HISTORY + "tokens/" + hashlib.sha256(token.encode()).hexdigest() + ".json"


def host_key(iid):
    return HISTORY + "hosts/" + iid + ".json"


def history_get(key):
    try:
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError as err:
        code = err.response["Error"]["Code"]
        if code == "NoSuchKey":
            return None
        # With prefix-only ListBucket rights, a missing object can return 403.
        if code == "AccessDenied":
            listed = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
            if not any(obj["Key"] == key for obj in listed.get("Contents", [])):
                return None
        raise
    return json.loads(body)


def history_put(rec):
    body = json.dumps(rec, sort_keys=True).encode()
    keys = [host_key(rec["instance_id"])] if rec.get("instance_id") else []
    if rec.get("client_token"):
        keys.append(token_key(rec["client_token"]))
    for key in keys:
        s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/json")


def base_record(name, h, iid):
    rec = dict(instance_id=iid, client_token=h["client_token"], name=name, size=h["type"],
               created_at=int(h["created"]))
    for key in ("owner", "allocation_id", "writer_generation", "storage_gib"):
        if h.get(key) not in (None, ""):
            rec[key] = h[key] if key in ("owner", "allocation_id") else int(h[key])
    return rec


def note(name, h, iid, **changes):
    """Keep a quota host's history current. Only hosts launched with a client token have any."""
    if h.get("client_token"):
        rec = {**base_record(name, h, iid), **(history_get(host_key(iid)) or {}), **changes}
        history_put({**rec, "updated_at": int(time.time())})


def tagmap(inst):
    return {t["Key"]: t["Value"] for t in inst.get("Tags", [])}


def live_by_token(token):
    flt = [{"Name": "tag:OmpFleet", "Values": ["astrid"]},
           {"Name": "tag:OttoQuotaToken", "Values": [token]}]
    found = []
    for page in ec2.get_paginator("describe_instances").paginate(Filters=flt):
        for reservation in page["Reservations"]:
            found.extend(i for i in reservation["Instances"]
                         if tagmap(i).get("OttoQuotaToken") == token and tagmap(i).get("OmpFleet") == "astrid")
    # A live machine outranks a finished one.
    return sorted(found, key=lambda i: i["State"]["Name"] in ("terminated", "shutting-down"))


def live_by_id(iid):
    try:
        reservations = ec2.describe_instances(InstanceIds=[iid])["Reservations"]
    except ClientError as err:
        if err.response["Error"]["Code"] == "InvalidInstanceID.NotFound":
            return None
        raise
    return next((i for r in reservations for i in r["Instances"]
                 if i["InstanceId"] == iid and tagmap(i).get("OmpFleet") == "astrid"), None)


def volumes_of(inst):
    return [dict(volume_id=m["Ebs"]["VolumeId"], delete_on_termination=bool(m["Ebs"].get("DeleteOnTermination")),
                 gib=None) for m in inst.get("BlockDeviceMappings", []) if "Ebs" in m]


def volume_gib(vid, gone=None):
    """One volume's GiB; ``gone`` if EC2 says it no longer exists; None if it cannot be read."""
    try:
        return int(ec2.describe_volumes(VolumeIds=[vid])["Volumes"][0]["Size"])
    except ClientError as err:
        return gone if err.response["Error"]["Code"] == "InvalidVolume.NotFound" else None


def retained_gib(volumes):
    """GiB that survive termination, or None when that cannot be established."""
    total = 0
    for vol in volumes:
        if not vol["delete_on_termination"]:
            gib = volume_gib(vol["volume_id"], gone=0)
            if gib is None:
                return None
            total += gib
    return total if volumes else None


def known_gib(rec):
    gib = rec.get("storage_gib")
    return ROOT_GIB if gib is None else int(gib)


def resolve_state(inst, rec):
    """EC2's word while it still lists the host. After the purge, only a recorded ending is final."""
    if inst:
        return inst["State"]["Name"]
    state = (rec or {}).get("state")
    return "terminated" if state in ENDING else state


def storage(rec, inst, state):
    """``(gib, verified, source)``. Unverified readings are the last known size, never a guess of zero."""
    known = known_gib(rec)
    volumes = (volumes_of(inst) if inst else []) or rec.get("volumes") or []
    if state == "terminated":
        survivors = retained_gib(volumes)
        if survivors is not None:
            return survivors, True, "delete_on_termination" if survivors == 0 else "describe_volumes"
    elif state not in ENDING and volumes:
        sizes = [volume_gib(vol["volume_id"]) for vol in volumes]
        if None not in sizes:
            return sum(sizes), True, "describe_volumes"
    return known, False, "history"


def quota_view(rec):
    state = rec["state"]
    answer = {"name": rec.get("name"), "instance_id": rec.get("instance_id"), "instance_type": rec["size"],
              "state": state, "client_token": rec["client_token"],
              "storage_gib": known_gib(rec)}
    for key in ("owner", "allocation_id", "writer_generation"):
        if rec.get(key) not in (None, ""):
            answer[key] = rec[key]
    return answer


def host_by_token(token):
    """``(host, recorded)``: the host this token bought, from EC2 while it lists it and from history after.

    ``host`` is None if neither knows one. ``recorded`` is whether history already names the machine.
    """
    stored = history_get(token_key(token))
    recorded = bool(stored and stored.get("instance_id"))
    live = live_by_token(token)
    inst = live[0] if live else None
    if inst is None and not recorded:
        return None, recorded
    rec = dict(stored or {}, client_token=token)
    if inst:
        rec.setdefault("volumes", volumes_of(inst))
        tags_ = tagmap(inst)
        rec.update(instance_id=inst["InstanceId"], size=inst["InstanceType"])
        rec.setdefault("created_at", int(time.time()))
        for key, tag in (("name", "Name"), ("allocation_id", "OttoAllocationId")):
            rec.setdefault(key, tags_.get(tag))
        if tags_.get("OttoWriterGeneration"):
            rec.setdefault("writer_generation", int(tags_["OttoWriterGeneration"]))
    rec["state"] = resolve_state(inst, rec)
    rec["storage_gib"] = known_gib(rec)
    if rec["state"] == "terminated" and rec.get("retained_storage_gib") is not None:
        rec["storage_gib"] = int(rec["retained_storage_gib"])
    return rec, recorded


def describe_token(token):
    host = host_by_token(token)[0]
    if host is None:
        return {"found": False}
    return {"found": True, "instance": quota_view(host)}


def reconcile(iid):
    inst = live_by_id(iid)
    try:
        rec = history_get(host_key(iid))
    except ClientError:
        if inst is None:
            raise
        rec = None
    if inst is None and rec is None:
        raise Refused("Instance unknown to this fleet")
    state = resolve_state(inst, rec)
    gib, verified, source = storage(rec or {}, inst, state)
    return dict(instance_id=iid, state=state, storage_gib=gib, verified=verified, source=source)


def dispatch(op, e):
    if op in ("outputs", "messages"):
        return artifacts(op, e["job_id"])
    if op == "describe_by_token":
        return describe_token(e["client_token"])
    if op == "reconcile_storage":
        return reconcile(e["instance_id"])
    if op == "result" and "command_id" not in e:
        # Read only the strongly consistent job record and its bound invocation.
        return result(e)
    # Strongly consistent reservations count even while EC2 visibility lags.
    hosts = table.get_item(Key={"key": "inventory"}, ConsistentRead=True).get("Item", {}).get("hosts", {})
    visible = {}
    live = {}
    count = 0
    dirty = False
    for i in inventory():
        state = i["State"]["Name"]
        live[i["InstanceId"]] = i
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
        quota = e.get("client_token")
        if quota:
            # quota: one token buys at most one machine, and a finished machine is still its answer.
            found, recorded = host_by_token(quota)
            if found:
                if found["size"] != kind or found.get("name") not in (None, name):
                    raise Refused("This client token was used for a different request")
                if not recorded:
                    try:    # Heal a history write that was lost after the machine was bought.
                        history_put({**found, "updated_at": int(time.time())})
                    except ClientError:
                        pass
                return {"instance": quota_view(found), "reused": True}
        fresh = name not in hosts
        if name in hosts:
            h = hosts[name]
            if h["type"] != kind:
                raise Refused("This name is reserved for a different type")
            if quota and h.get("client_token") != quota:
                raise Refused("This name is reserved for a different client token")
            if "id" in h:
                return {"instance": view(name, h, visible.get(name, "unconfirmed")), "existing": True,
                        **({"reused": True} if quota else {})}
            if int(time.time()) - int(h["created"]) > 3600:
                raise Refused("Unresolved launch over one hour old. Ask the administrator to reconcile it")
        else:
            if count + len(hosts) - len(visible) >= 50:
                raise Refused("Fifty slots in use, including stopped and unconfirmed machines")
            h = {"token": quota or uuid.uuid4().hex, "type": kind, "created": int(time.time()),
                 "lease_until": int(time.time()) + 7200}
            if e.get("owner"):
                h["owner"] = e["owner"]
            if quota:
                h["client_token"] = quota
                if e.get("allocation_id"):
                    h["allocation_id"] = e["allocation_id"]
                if e.get("writer_generation"):
                    h["writer_generation"] = int(e["writer_generation"])
                # Written before anything is bought: no history store, no machine.
                history_put({**base_record(name, h, None), "state": "launching", "updated_at": int(time.time())})
            hosts[name] = h
            save(hosts)
        try:
            inst = ec2.run_instances(
                LaunchTemplate={"LaunchTemplateId": template, "Version": "1"},
                MinCount=1, MaxCount=1, ClientToken=h["token"], InstanceType=kind,
                TagSpecifications=[{"ResourceType": "instance", "Tags": [
                    {"Key": "Name", "Value": name}, {"Key": "OmpFleet", "Value": "astrid"}]
                    + ([{"Key": "OttoQuotaToken", "Value": quota}]
                       + [{"Key": key, "Value": str(h[field])} for key, field in
                          (("OttoAllocationId", "allocation_id"), ("OttoWriterGeneration", "writer_generation"))
                          if h.get(field) is not None] if quota else [])}]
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
        if quota:
            volumes = volumes_of(inst)
            sizes = [volume_gib(vol["volume_id"]) for vol in volumes]
            for vol, gib in zip(volumes, sizes):
                vol["gib"] = gib
            verified = bool(volumes) and None not in sizes
            h["storage_gib"] = sum(sizes) if verified else ROOT_GIB
        save(hosts)
        if quota:
            note(name, h, h["id"], state=inst["State"]["Name"], volumes=volumes, storage_verified=verified)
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
            note(name, h, iid, state=state)
        elif op == "stop" and state == "running":
            state = ec2.stop_instances(InstanceIds=[iid])["StoppingInstances"][0]["CurrentState"]["Name"]
            note(name, h, iid, state=state)
        elif op == "terminate":
            if h.get("client_token"):
                # Recorded before the call: an ending the history cannot hold is never started.
                volumes = volumes_of(live[iid]) or (history_get(host_key(iid)) or {}).get("volumes") or []
                note(name, h, iid, state="terminating", volumes=volumes)
            state = ec2.terminate_instances(InstanceIds=[iid])["TerminatingInstances"][0]["CurrentState"]["Name"]
            if h.get("client_token"):
                note(name, h, iid, state=state, terminated_at=int(time.time()),
                     retained_storage_gib=retained_gib(volumes))
            if state in ("terminated", "shutting-down"):
                del hosts[name]
                save(hosts)
        elif (op == "start" and state not in ("pending", "running")) or (op == "stop" and state not in ("stopping", "stopped")):
            raise Refused("Wait for the current state transition before retrying")
        return {"instance": view(name, h, state)}
    if op == "terminate":
        # quota: a replay after the registry forgot the host answers from history, and never terminates twice.
        try:
            rec = history_get(host_key(iid))
        except ClientError:
            rec = None
        if rec and rec.get("client_token"):
            state = resolve_state(live_by_id(iid), rec)
            if state in ("shutting-down", "terminated"):
                return {"instance": quota_view({**rec, "state": state}), "existing": True}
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
