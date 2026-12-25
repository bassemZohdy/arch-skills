# Example payments platform

An illustrative submission for the design-review example. It describes no real system.

## Context

Customers of three web shops pay for their orders on this platform. It authorizes and settles payments through one
external payment gateway.

## Services

| Service | Owns | Calls |
| --- | --- | --- |
| `payment-service` | Payment state | `ledger-service`, the gateway through `gateway-client` |
| `ledger-service` | Ledger entries | Nothing |

Each service has its own database and is deployed on its own by the payments team.

## Failure handling

`payment-service` retries a failed authorization once. The gateway client library also retries on its own, and this
cannot be switched off. The library's configuration caps the total number of attempts, and every request carries an
idempotency key.

## Recovery

Settlement has a recovery time objective of 30 minutes. No restore or failover exercise has been run yet.
