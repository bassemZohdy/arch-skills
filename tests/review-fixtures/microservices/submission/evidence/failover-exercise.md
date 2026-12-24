# Failover exercise

Part of a synthetic test fixture. It describes no real company, person or system.

- Date: 2026-04-09
- Revision: parcel-tracking r12
- Environment: acceptance, both sites

Site North was disconnected. Site South kept serving its own depots. The scans of the depots that use site North were
accepted there after 9 minutes, and the scans of 20 seconds were lost. The objectives are 30 minutes and 1 minute
(REQ-006).

| Part | Result |
| --- | --- |
| Identity | Services used the identity provider at site South |
| Keys | Read from the replicated key store |
| DNS | Switched by the platform within 2 minutes |
| External dependencies | The text message gateway was reached from site South |

No database was restored from a backup in this exercise.
