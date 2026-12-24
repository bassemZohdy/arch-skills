# Restore and failover exercise

Part of a synthetic test fixture. It describes no real company, person or system.

- Date: 2026-04-18
- Revision: order-desk r7
- Environment: production database backup, standby installation at site B

## Restore

The backup of the previous night and the transaction log were restored at site B. The restored data ended 6 minutes
before the simulated loss. The objective is 15 minutes (REQ-007).

## Failover

Order entry was available at site B 2 hours and 50 minutes after the simulated loss. The objective is 4 hours (REQ-007).

## Included in both exercises

| Part | Result |
| --- | --- |
| Identity | Clerks signed in through the directory replica at site B |
| Keys | The application read its keys from the replicated key store |
| DNS | The name was switched to site B and reached all clerks after 12 minutes |
| External dependencies | The payment file reached the bank's test gateway from site B |
