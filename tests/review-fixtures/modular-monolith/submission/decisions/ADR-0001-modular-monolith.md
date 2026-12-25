# ADR-0001: Build the order desk as a modular monolith

Part of a synthetic test fixture. It describes no real company, person or system.

- Status: Accepted on 2026-02-10 by the product owner and the lead architect
- Affects: DES-001, DES-002, DES-003

## Context

One team of five builds and runs the system (CON-001). Confirming an order touches orders, stock and invoices, and the
three must agree at once (REQ-002, REQ-003). Forty clerks create a small load (REQ-005).

## Options considered

1. One application without internal boundaries. Simple to start with, but earlier systems of this kind became hard to change.
2. One application with three modules and enforced interfaces. One transaction covers an order, and one team can run it.
3. Three separately deployed services. Independent releases, which one team does not need, at the price of distributed
   transactions between orders, stock and invoices.

## Decision

Option 2.

## Consequences

- All modules are released together.
- The module boundaries have to be enforced by the build, because the language does not do it.
- Splitting off a module later needs a new decision, and its schema is already separate.
