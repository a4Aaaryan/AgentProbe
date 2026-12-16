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
Live integration tests use HTTPX MockTransport; no paid calls have been made.

LocalGovernor reserves conservative per-request input/output cost before sending
and uses a lock for concurrent reservations. Share one governor across adapters
to enforce a batch-wide budget. Unknown usage, failed requests and cancelled
requests retain reservations; they are not refunded as zero. Rate limits fail
closed when full, rather than silently queuing indefinitely. Defaults are 60
requests and 100,000 reserved tokens per rolling minute; configure for the provider.

Configure max_input_tokens to a safe provider/model input ceiling and
max_output_tokens to its supported generation bound. Serialized UTF-8 bytes plus
512 framing tokens must fit the input bound. This is conservative for ordinary
byte-based tokenizers but is not a universal tokenizer guarantee. A deployment
must verify its tokenizer and billable categories; tools/provider reasoning fees,
pricing changes and provider billing errors are outside an estimate's guarantee.
An unexpectedly larger billable response exhausts the governor and stops calls.
Use provider-side hard spending controls when available. Unknown usage makes
token-budgeted execution stop. No automated experiment launches paid work.
