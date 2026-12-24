# Parcel tracking: confirmed requirements

A synthetic test fixture. It describes no real company, person or system.

| Id | Requirement |
| --- | --- |
| REQ-001 | Depots report each parcel scan. The system accepts 2,000 scans per second in the evening peak and rejects at most 0.1 % of them. The threshold comes from the approved service level objective SLO-06, which is based on the depots' working times. |
| REQ-002 | Customers and partner carriers can look up the latest status of a parcel. |
| REQ-003 | A customer gets exactly one text message when the parcel is out for delivery. |
| REQ-004 | A status lookup takes at most 300 ms at the 95th percentile at 500 lookups per second. The threshold comes from the approved service level objective SLO-07, which is based on how long customers wait before they call. |
| REQ-005 | Three partner carriers receive the scan events of their parcels. |
| REQ-006 | After the loss of a site, scans are accepted again within 30 minutes (recovery time objective), with at most 1 minute of lost scans (recovery point objective). |

| Id | Constraint |
| --- | --- |
| CON-001 | Three teams (intake, tracking and messaging) release independently of each other. |
| CON-002 | All services run as containers on the company's platform in two sites. |
