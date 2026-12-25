# ADR-0002: Billing does not call orders

Part of a synthetic test fixture. It describes no real company, person or system.

- Status: Superseded by ADR-0003 on 2026-06-10. Accepted on 2026-04-21 by the lead architect
- Affects: DES-001, DES-003

## Context

In r6, `billing` asked `orders` for the delivery address while `orders` was calling `billing`. The two modules depended
on each other.

## Options considered

1. Keep the call and accept the cycle. No work now, but neither module can be tested alone.
2. Pass the address in the call that creates the invoice. A small change to one interface.

## Decision

Option 2.

## Consequences

- The invoice keeps the address as it was at confirmation. A later change of address does not alter it.
- The interface of `billing` has one more parameter.
