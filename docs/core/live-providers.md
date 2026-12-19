# Live providers

LiveAdapter uses HTTPX with the OpenAI-compatible Chat Completions function-call
protocol: [official function calling reference](https://developers.openai.com/api/docs/guides/function-calling).
Choose a provider/model supporting this protocol; models requiring Responses
are not supported by this adapter. No model or current pricing is assumed.

Pass explicit RunConfig pricing (USD per million input/output tokens), source,
effective date, allow_paid=True and api_spending_limit, plus credentials outside
RunConfig. The API key is sent in Authorization and never persisted. The adapter
does not follow redirects and does not inherit proxy credentials. It records
usage and public tool actions without saving reasoning fields.

Basic, improved and safeguarded variants change only the system prompt.
Environment permissions, policies, initial state and budgets remain identical.
`safeguarded` is prompt-based, not an independent deterministic safeguard layer.
Common transactional environment, permission and budget checks apply to all variants.
Live integration tests use HTTPX MockTransport; no paid calls have been made.

LocalGovernor reserves conservative per-request input/output cost before sending
and uses a lock for concurrent reservations. Share one governor across adapters
to enforce a batch-wide budget. Unknown usage, failed requests and cancelled
requests retain reservations; they are not refunded as zero. Rate pressure waits
without holding the lock, bounded by --max-rate-wait (default 60 seconds) and
the execution timeout. --requests-per-minute (default 60), --tokens-per-minute
(default 100000), AGENTPROBE_REQUESTS_PER_MINUTE and AGENTPROBE_TOKENS_PER_MINUTE
configure provider-appropriate limits. Known actual tokens reconcile the window.
Temporary rate pressure/HTTP 429 is provider_error with rate_limited failure
classification and retry_after_seconds in the model-end event; permanent spend
exhaustion remains budget_exhausted / api_spending_limit. A request larger than
TPM capacity is rejected. No unbounded provider retry loop is introduced.

Configure max_input_tokens to a safe provider/model input ceiling and
max_output_tokens to its supported generation bound. Serialized UTF-8 bytes plus
--input-token-margin (default 512) must fit the input bound. Each request reserves
this actual byte count plus margin and output allowance, rather than always
charging the full configured input ceiling. This is conservative for ordinary
byte-based tokenizers but is not a universal tokenizer guarantee. A deployment
must verify its tokenizer and billable categories; tools/provider reasoning fees,
pricing changes and provider billing errors are outside an estimate's guarantee.
An unexpectedly larger billable response exhausts the governor and stops calls.
Use provider-side hard spending controls when available. Unknown usage makes
token-budgeted execution stop. No automated experiment launches paid work.

Existing RunRecord.metadata and RunConfig.metadata carry provenance: effective
variant, prompt version/SHA-256, credential-free provider endpoint/protocol,
token/rate bounds, case/dataset fingerprint, source revision/dirty flag and
package-code digest. The CLI fingerprints the complete ordered dataset; direct
run_case labels the single-case scope. Offline adapters with no prompt use null.
Set AGENTPROBE_SOURCE_REVISION for detached installed packages; a matching Git
checkout supplies it automatically. Missing revisions are null, never invented.
Verifier image builds record the tested commit. A recorded seed controls core
and adapter randomness, not deterministic hosted-model responses. Provenance
stays evaluator-private and never enters agent context.
