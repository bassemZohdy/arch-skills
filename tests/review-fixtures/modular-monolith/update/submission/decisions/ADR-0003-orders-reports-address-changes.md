# ADR-0003: Orders reports address changes to billing

Part of a synthetic test fixture. It describes no real company, person or system.

- Status: Accepted on 2026-06-10 by the lead architect
- Supersedes: ADR-0002
- Affects: DES-001, DES-003

## Context

An unpaid invoice has to show the current delivery address (REQ-008). Under ADR-0002 an invoice keeps the address as it
was when the order was confirmed. The reason for ADR-0002 still holds: `billing` and `orders` must not depend on each
other in both directions.

## Options considered

1. `billing` asks `orders` for the address whenever it shows an invoice. The address is always current, but the cycle that
   ADR-0002 removed comes back.
2. `orders` calls `billing` when an address changes, and `billing` updates the unpaid invoices. One more call in the
   direction that already exists.

## Decision

Option 2.

## Consequences

- An address change and the update of the unpaid invoices succeed or fail together.
- A paid invoice keeps its address, so the interface of `billing` has to know which invoices are paid.
