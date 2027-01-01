# Principal-bound attribution receipts

The dedicated Chairman identity rule remains in force. The receipt verifier is an
integration boundary for an offline candidate; it does not authorize sharing a
GitHub identity or establish that a shared-login message is trusted. Do not enable
shared identity until the owner approves the rule change and every authoritative
reader and its deployment bindings have migrated and passed review.

A broker may give an object a receipt identifier, but the identifier and visible
role text are only hints. A trusted reader must independently load the immutable
broker record using an authenticated store, fetch the GitHub object, and obtain
the expected principal, role, job and current generation from trusted sources.
The expected operation, numeric repository ID, target and GitHub object ID must
also come from trusted context, not from the record or message being evaluated.
`otto.runtime.trusted_receipts.verify_trusted_receipt` compares those values and
SHA-256 of exact fetched bytes, checks UTC issuance and expiry against a trusted
clock and bounded maximum age, and then consumes the receipt.

The `ReceiptStore` adapter must implement authenticated immutable `load` and a
persistent atomic `consume_once(receipt_id, reader_id)` compare-and-set. Reader
IDs are stable, configured identities, not sender input: a retry to the same reader
must fail, while distinct authorized readers can each consume once. An in-memory
set or a read-then-write check is insufficient across processes or restarts.
Failures and unavailable stores must refuse authority. `AwsReceiptStore` implements
this interface using an injected S3 client and DynamoDB conditional put. Configure
an immutable broker-only S3 bucket and prefix and a DynamoDB table with the string
partition key `receipt_reader`; grant only authorized readers conditional writes.
The adapter cannot prove those resource policies. Do not configure TTL on replay
records. It reads schema 1 broker result envelopes with nested receipt fields.

The broker and each reader must agree on a versioned encoding for the exact
object bytes and operation-specific target before accepting a receipt. For a
comment, the bytes are the fetched body encoded as UTF-8. Broker publication uses
ASCII lowercase full commit SHA for a push or merge, and UTF-8 JSON.stringify of
`[title, body]` for an opened pull request. Targets are `refs/heads/<head>` or
`pulls/<number>`; object IDs are the commit SHA for a push and numeric PR ID for
an open or merge. Readers must fetch these values independently and reproduce
those bytes exactly. Other object types must be held. A receipt can only be issued after the GitHub
object and its immutable ID are known. Any writer or reader migration must account
for update, deletion, retry and unknown-effect outcomes without reusing evidence.

`verify_principal_handshake` combines the existing controller handshake with a
receipt for the fetched comment and checks its job and generation against the
handshake. The caller still supplies independently established context and clock.

## Board evidence and OMP delivery

The Otto CLI and the Python watcher used by the OMP Otto transport accept an
opt-in, administrator-controlled `OTTO_BOARD_RECEIPTS` JSON binding. The CLI
applies it to board reads and watches, dispatch observations, delivery evidence,
communications, outstanding mail, board health, Pulse and role-wake boot.
Sessionless readers verify messages without assigning them automatic wake
authority. Programmatic controllers can inject the same policy. If the host
requires receipts, an unbound reader refuses.

Quick Chat and the Lead digest also read GitHub threads directly. When the
receipt policy is active, login-only worker requests in these readers are
context only, even when the login appears on a trusted route. Quick Chat
continues to identify the owner by numeric ID. Only the configured owner's
asks remain actionable in the digest. Route worker requests through a
receipt-verifying board reader.

It has four required fields, `reader_id`, `bucket`, `index_table` and `region`.
Use a stable reader ID per durable watch and install boto3 in the interpreter.
The controller must own these settings, its Python checkout, credential
source and journal. Do not allow job payloads or untrusted workspace config
to override them. A receipt-verifying OMP watcher inherits the host environment
and executable search path. The generic GitHub and hub transports do not use this
verification path. Do not authorize a shared login through those transports.

An independent controller binds each GitHub object to the authorized job.
The index uses a strongly consistent DynamoDB lookup on string `pk` equal to
`board/<repository_id>/<segment_issue>/<comment_id>`. The JSON string
`record` must hold the expected STS session ARN in `principal`, the policy
role in `role`, `job_id`, integer `generation`, a millisecond `expires_at`,
and the broker result key in `receipt_id`. Remove obsolete assignments on
handoff. Never derive the expected identity from the receipt, the author's
login or the comment text. The broker binds `post_board_comment` to
`issues/<segment_issue>`, the native decimal comment ID and exact UTF-8 bytes.
Give the reader only consistent GetItem and scoped GetObject permissions.

Repeatable board reads validate without consuming a receipt. The journal binds
the reader scope, object identity, authenticated attribution and content before
adapter delivery. Before any confirmed unsent attempt, the watch refreshes the
exact native comment and verifies the current assignment and freshness again.
It preserves accepted history and reconciles ambiguous attempts with the
adapter before considering another delivery.

A missing association or result for a new comment holds the cursor within the
five-minute freshness window following native creation. Expired, mismatched
and withdrawn authority is recorded as filtered. A genuine delayed message
that misses its window needs a new, independently authorized publication.
Store access failures hold the cursor. The OMP watcher retries in bounded poll
intervals, and its normal startup deadline still applies. Resume a stopped
watch using the same journal once access is restored. Migrate a saved watch
by draining, recording the last proven watermark and enrolling the new binding
under an independently reviewed handoff.

The dedicated-identity deployment rule remains in effect. The association
producer, deployed relay and schedules, current generation fencing, and
removal of legacy entitlements require a coordinated rollout before any
shared Chairman identity can be used.
