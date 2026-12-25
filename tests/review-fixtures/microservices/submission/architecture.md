# Parcel tracking architecture

A synthetic test fixture. It describes no real company, person or system. Baseline: parcel-tracking r12.

## Context

Depot scanners report each scan of a parcel. Customers and partner carriers look up where a parcel is. Customers get a
text message through an external text message gateway.

## Service view

| Id | Service | Team | Responsibility | Data that it alone writes |
| --- | --- | --- | --- | --- |
| DES-001 | `scan-intake` | Intake | Accepts scans and publishes them | Database `scans` |
| DES-002 | `tracking` | Tracking | Keeps the latest status and answers lookups | Database `parcel_status` |
| DES-003 | `customer-messages` | Messaging | Sends one text message per delivery | Database `message_log` |

Each service is built, released and scaled on its own. No service reads the database of another service.

## Interactions

| From | To | Kind | Contract |
| --- | --- | --- | --- |
| Depot scanner | `scan-intake` | HTTP, the scanner waits for the answer | `api/tracking-api.json` |
| Customer or partner | `tracking` | HTTP, the caller waits for the answer | `api/tracking-api.json` |
| `scan-intake` | `tracking`, partner carriers | Event on channel `scan-recorded` | `api/parcel-events.json` |
| `tracking` | `customer-messages` | Event on channel `parcel-out-for-delivery` | `api/parcel-events.json` |

`customer-messages` also calls the external text message gateway over HTTP and waits for the answer. The provider of the
gateway owns that contract.

## Retries

- Depot scanner to `scan-intake`: the scanner is the only retry owner and stops after five attempts. The scan id makes a
  repeated scan harmless.
- Customer or partner to `tracking`: only the caller may repeat a lookup, at most three times. The platform and the service
  never do.
- `scan-recorded` to `tracking` and the partner carriers: the broker is the only retry owner. After five deliveries it
  sets the event aside and alerts the team of the receiver.
- `customer-messages` to the text message gateway: the client library repeats a failed call up to three times. When all
  three fail, the event stays on the channel and the broker delivers it again. The number of deliveries is not limited.

## Status cache

`tracking` keeps the latest status of recently requested parcels in memory. It drops an entry as soon as a
`scan-recorded` event for that parcel arrives, and after 60 seconds at the latest. A reader can therefore see a status
that is up to 60 seconds old.

## Deployment view

| Service | Site North | Site South |
| --- | --- | --- |
| `scan-intake` | Serves traffic | Serves traffic |
| `tracking` | Serves traffic | Serves traffic |
| `customer-messages` | Serves traffic | Serves traffic |
| `parcel-pricing` | Serves traffic | Serves traffic |

Both sites serve traffic at the same time. The platform sends each request to the nearer site and to the other one when
a site is down.

## Threats

Threats and their controls are described in the threat model on the security team's internal wiki. It is not part of this
submission.

## Recovery

The objectives are in REQ-006. A failover exercise took place on 2026-04-09 (`evidence/failover-exercise.md`). A restore
exercise has not been done yet.
