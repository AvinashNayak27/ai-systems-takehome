# Submission — Avinashnayak

## What I saw as the core issue

The most critical problem was that the server blindly returned whatever the model responded with—often unstructured, sometimes invalid, and without any safeguards. This meant that if the model's output wasn't perfectly formatted JSON as expected, the app could crash, give nonsense outputs, or silently fail. Without validation or error handling, reliability was fundamentally compromised.

## What I built (and what I intentionally skipped)

To address this, I:
- Added a schema definition for the model’s output and steered the prompt to ensure structured replies.
- Used Pydantic to validate responses—every output must now match the expected array of `{item, amount, category}` objects, with category restricted to valid enum values.
- Implemented robust error handling: clear error codes and structured messages for bad input, model/API failure, or invalid output.
- Introduced a one-time corrective retry: if the first response doesn’t validate, I send the failure details back to the model for a fix.
- Improved backend logging: each parse logs the input, raw model output, parsed result or error—with log context now always visible (manual fix since Python’s default logging omits extra fields by default).

Deliberately left out for brevity: additional retries, API rate limiting, automated or unit tests, and more production-grade polish (logging to file, health checks, etc.).

## Remaining gaps and what I’d fix with more time

With this setup, the main reliability gap is persistent model misbehavior or outages—if the model never produces valid output (after retry), parsing still fails. There’s also no protection against repeated malformed input, DOS, or flaky network errors. If the Anthropic API is down, you get a 502 but no further resilience.

With more time, I’d:
- Implement exponential backoff and more sophisticated retries.
- Add input/output rate limiting and request size caps.
- Write tests for edge cases and validation failures.
- Add monitoring and alerts for model/API health.
- Harden the deployment (timeouts, circuit breakers, robust logging backend).

## How I used AI tools (and how I verified or corrected outputs)

I used AI (mainly Cursor and Anthropic docs) to quickly scaffold the structured parsing, error flows, and some boilerplate. For critical logic (schema, retries, logging), I reviewed and edited the generated code: 
- Noticed logging wasn’t showing all fields—diagnosed Python log formatting as the cause and rewrote log statements to JSON-embed context.
- Ran end-to-end through the UI to confirm correct validation and error handling, and manually tested server logs after making changes.

In short, I relied on AI for rapid iteration, but validated behavior myself and reviewed/fixed any subtle bugs or mismatches before submission.
