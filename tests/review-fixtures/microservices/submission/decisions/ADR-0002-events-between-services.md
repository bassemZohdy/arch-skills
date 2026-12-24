# ADR-0002: Connect the services with events

Part of a synthetic test fixture. It describes no real company, person or system.

- Status: Accepted on 2026-01-26 by the platform board
- Affects: DES-001, DES-002, DES-003

## Context

A scan has to reach `tracking` and three partner carriers (REQ-005). A slow receiver must not delay a depot (REQ-001).

## Options considered

1. `scan-intake` calls each receiver over HTTP. Easy to follow, but the depot waits for the slowest receiver.
2. `scan-intake` publishes one event, and the receivers read it at their own pace. Needs a broker and versioned events.

## Decision

Option 2. The channels and messages are described with AsyncAPI in `api/parcel-events.json`.

## Consequences

- Receivers must handle an event that is delivered more than once. `customer-messages` looks in its message log before it
  sends, so a repeated event leads to no second text message.
- The broker becomes a dependency of every service.
