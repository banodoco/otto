import { BrokerRefusal, createBrokerV1 } from "./broker_v1.mjs";
import { gitHubConnector } from "./github_v1.mjs";

const S = (value) => ({ S: value });
const N = (value) => ({ N: String(value) });

export function awsControls({ db, command, table }) {
  const get = async (pk) => (await db.send(command("GetItem", {
    TableName: table, Key: { pk: S(pk) }, ConsistentRead: true,
  }))).Item;
  return {
    async read(pk) {
      const item = await get(pk);
      if (!item) return null;
      return { ...JSON.parse(item.record.S), revision: item.revision.S };
    },
    async effect(pk) {
      const item = await get(pk);
      if (!item) return null;
      return { input_digest: item.digest.S, state: item.state.S, attempt: Number(item.attempt?.N),
        recovery: item.recovery?.S,
        result: item.result ? JSON.parse(item.result.S) : undefined };
    },
    async reserve(effect, quota) {
      // One transaction fences stale or racing retries and records enough
      // information to reconcile even if the process dies before the S3 write.
      const { attempt, previous, reservation } = effect;
      if (!Number.isSafeInteger(attempt) || attempt < 1 || !reservation) throw Error("Missing attempt");
      const record = S(JSON.stringify(reservation));
      const next = {
        TableName: table, Item: { pk: S(effect.key), digest: S(effect.input_digest),
          attempt: N(attempt), state: S("reserved"), reservation: record },
        ConditionExpression: "attribute_not_exists(pk)",
      };
      const recoveryChecks = [];
      if (previous) {
        if (previous.attempt !== attempt - 1 || !["held", "released"].includes(previous.state)) {
          throw Error("Invalid retry");
        }
        next.ConditionExpression = "#state = :prior AND #attempt = :old AND digest = :digest AND attribute_not_exists(#result)";
        next.ExpressionAttributeNames = { "#state": "state", "#attempt": "attempt", "#result": "result" };
        next.ExpressionAttributeValues = { ":prior": S(previous.state), ":old": N(previous.attempt),
          ":digest": S(previous.input_digest) };
        if (previous.state === "released") {
          // Only the operator can create the matching immutable release.
          if (!previous.recovery || previous.recovery !== effect.recovery_key) throw Error("Missing recovery");
          next.ConditionExpression += " AND #recovery = :key";
          next.ExpressionAttributeNames["#recovery"] = "recovery";
          next.ExpressionAttributeValues[":key"] = S(previous.recovery);
          recoveryChecks.push({ ConditionCheck: {
            TableName: table, Key: { pk: S(previous.recovery) },
            ConditionExpression: "#outcome = :absent AND digest = :digest",
            ExpressionAttributeNames: { "#outcome": "outcome" },
            ExpressionAttributeValues: { ":absent": S("not-applied"), ":digest": S(previous.input_digest) },
          } });
        }
      }
      try {
        await db.send(command("TransactWriteItems", { TransactItems: [
          ...effect.controls.map(({ key, revision }) => ({ ConditionCheck: {
            TableName: table, Key: { pk: S(key) },
            ConditionExpression: "revision = :revision",
            ExpressionAttributeValues: { ":revision": S(revision) },
          } })),
          { Put: next },
          { Update: {
            TableName: table, Key: { pk: S(quota.key) },
            UpdateExpression: "SET #ttl = if_not_exists(#ttl, :ttl) ADD #count :one",
            ConditionExpression: "attribute_not_exists(#count) OR #count < :limit",
            ExpressionAttributeNames: { "#count": "count", "#ttl": "ttl" },
            ExpressionAttributeValues: { ":one": N(1), ":limit": N(quota.limit),
              ":ttl": N(Math.floor(Date.now() / 1000) + 2 * 24 * 60 * 60) },
          } },
          { Update: {
            TableName: table, Key: { pk: S(effect.lock_key) },
            UpdateExpression: "SET held_by = :effect, held_attempt = :attempt",
            ConditionExpression: "attribute_not_exists(held_by)",
            ExpressionAttributeValues: { ":effect": S(effect.key), ":attempt": N(attempt) },
          } },
          { Put: { TableName: table, Item: { pk: S(effect.attempt_key), record },
            ConditionExpression: "attribute_not_exists(pk)" } },
          ...recoveryChecks,
        ] }));
        return true;
      } catch (error) {
        if (error?.name === "TransactionCanceledException"
          && error.CancellationReasons?.[effect.controls.length + 1]?.Code === "ConditionalCheckFailed") {
          throw new BrokerRefusal(429, "quota-exhausted", "The current hourly quota is exhausted.");
        }
        if (error?.name === "TransactionCanceledException" && error.CancellationReasons?.some(
          (reason) => reason.Code === "ConditionalCheckFailed",
        )) return false;
        throw error;
      }
    },
    async mark(effect, state, result) {
      const values = { ":state": S(state), ":digest": S(effect.input_digest), ":attempt": N(effect.attempt),
        ":reserved": S("reserved"), ":applying": S("applying") };
      if (result !== undefined) values[":result"] = S(JSON.stringify(result));
      const update = {
        TableName: table, Key: { pk: S(effect.key) },
        UpdateExpression: result === undefined ? "SET #state = :state" : "SET #state = :state, #result = :result",
        ConditionExpression: "digest = :digest AND #attempt = :attempt AND (#state = :reserved OR #state = :applying)",
        ExpressionAttributeValues: values,
        ExpressionAttributeNames: { "#state": "state", "#attempt": "attempt",
          ...(result === undefined ? {} : { "#result": "result" }) },
      };
      if (state === "complete" || state === "held") {
        await db.send(command("TransactWriteItems", { TransactItems: [
          { Update: update },
          { Update: {
            TableName: table, Key: { pk: S(effect.lock_key) }, UpdateExpression: "REMOVE held_by, held_attempt",
            ConditionExpression: "held_by = :effect AND held_attempt = :attempt",
            ExpressionAttributeValues: { ":effect": S(effect.key), ":attempt": N(effect.attempt) },
          } },
        ] }));
      } else {
        await db.send(command("UpdateItem", update));
      }
    },
  };
}

export function offlineEntry(capability) {
  let inner;
  return async (event) => {
    // Avoid loading SDKs or reading deployment settings on the default-off path.
    if (process.env.BROKER_V1_ENABLED !== "true") {
      return createBrokerV1(capability, { env: { enabled: false } })(event);
    }
    try {
      inner ??= await fromEnvironment(capability);
      return inner(event);
    } catch {
      return createBrokerV1(capability, {})(event);
    }
  };
}

async function fromEnvironment(capability) {
  const env = process.env;
  const policy = JSON.parse(env.BROKER_V1_POLICY_JSON ?? "null");
  if (!policy || !env.BROKER_V1_WRITER || !env.BROKER_V1_CONTROL_TABLE || !env.BROKER_V1_AUDIT_BUCKET
    || !env.BROKER_V1_SECRET_ARN) throw new Error("Missing capability configuration");
  const [ddb, s3, secrets] = await Promise.all([
    import("@aws-sdk/client-dynamodb"), import("@aws-sdk/client-s3"), import("@aws-sdk/client-secrets-manager"),
  ]);
  const db = new ddb.DynamoDBClient({});
  const storage = new s3.S3Client({});
  const vault = new secrets.SecretsManagerClient({});
  return createBrokerV1(capability, {
    env: { enabled: true, writer: env.BROKER_V1_WRITER },
    policy,
    control: awsControls({ db, table: env.BROKER_V1_CONTROL_TABLE,
      command: (name, value) => new ddb[`${name}Command`](value) }),
    audit: {
      async append(key, data) {
        await storage.send(new s3.PutObjectCommand({
          Bucket: env.BROKER_V1_AUDIT_BUCKET, Key: key, IfNoneMatch: "*",
          ContentType: "application/json", Body: JSON.stringify(data),
        }));
      },
    },
    github: gitHubConnector({
      async readSigningKey() {
        const version = env.BROKER_V1_SECRET_VERSION;
        if (!version || !/^[a-zA-Z0-9-]{32,64}$/u.test(version)) throw new Error("Unpinned signing key");
        const result = await vault.send(new secrets.GetSecretValueCommand({
          SecretId: env.BROKER_V1_SECRET_ARN, VersionId: version,
        }));
        if (result.VersionId !== version || result.ARN !== env.BROKER_V1_SECRET_ARN) {
          throw new Error("Unexpected signing key version");
        }
        return result.SecretString;
      },
      gitExecutable: env.BROKER_V1_GIT_EXECUTABLE || "/opt/bin/git",
    }),
  });
}
