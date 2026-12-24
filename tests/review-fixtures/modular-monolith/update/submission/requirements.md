# Order desk: confirmed requirements

A synthetic test fixture. It describes no real company, person or system.

| Id | Requirement |
| --- | --- |
| REQ-001 | Forty clerks enter and change wholesale orders during business hours. |
| REQ-002 | Confirming an order reserves its stock. The stock of an article never drops below zero. |
| REQ-003 | Each confirmed order is invoiced exactly once. |
| REQ-004 | The scanner app in the warehouse reads open orders and reports picked quantities over HTTP. |
| REQ-005 | Confirming an order takes at most 800 ms at the 95th percentile while 40 clerks confirm one order per minute each. The threshold comes from the approved service level objective SLO-01, which is based on interviews with clerks. |
| REQ-006 | Searching old orders must be fast. |
| REQ-007 | After the loss of the main site, order entry is available again within 4 hours (recovery time objective), with at most 15 minutes of lost data (recovery point objective). |
| REQ-008 | An unpaid invoice shows the current delivery address of the customer. |

| Id | Constraint |
| --- | --- |
| CON-001 | One team of five developers builds and runs the system. |
| CON-002 | It runs on the company's virtual machines in two sites. |
