# ADR-0001: Build parcel tracking as three separate services

Part of a synthetic test fixture. It describes no real company, person or system.

- Status: Accepted on 2026-01-19 by the platform board
- Affects: DES-001, DES-002, DES-003

## Context

Three teams have to release independently (CON-001). Scans arrive in a steep evening peak (REQ-001), while lookups follow
the working day (REQ-004).

## Options considered

1. One application with three modules. One release for all, which conflicts with CON-001, and lookups would have to be
   scaled together with the scan peak.
2. Three services, each with its own database. Independent releases and scaling, at the price of eventual consistency
   between a scan and its status.

## Decision

Option 2.

## Consequences

- A lookup can miss a new scan for a short time. The architecture limits that time to 60 seconds.
- Each team operates its own service and is on call for it.
