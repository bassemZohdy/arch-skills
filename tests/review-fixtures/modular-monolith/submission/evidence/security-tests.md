# Security tests

Part of a synthetic test fixture. It describes no real company, person or system.

- Date: 2026-05-05
- Revision: order-desk r7

| Test | Checks | Result |
| --- | --- | --- |
| S-1 | A clerk without permission for a customer group cannot change its orders (T-01) | Passed: 24 of 24 attempts were refused |
| S-2 | The scanner API refuses calls without a client certificate and calls from outside the warehouse network (T-02) | Passed: all calls were refused |
