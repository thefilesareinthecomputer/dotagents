# Design

The relay sends model calls and retries the ones that fail.

## Retry policy

Waits double after each failure, up to 30 seconds. See [the client](../src/relay/client.py) and [budgets](#budgets).

## Budgets

Each run has a token budget; spending past it raises an error.
