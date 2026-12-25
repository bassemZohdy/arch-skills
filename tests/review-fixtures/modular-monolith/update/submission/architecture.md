# Order desk architecture

A synthetic test fixture. It describes no real company, person or system. Baseline: order-desk r8.

## Context

Clerks take wholesale orders by phone and enter them in the order desk. The warehouse picks the goods with a scanner
app. The bank receives a payment file each night.

## Module view

The order desk is one deployable application with three internal modules. Each module has a public interface, and the
other modules may use nothing else. The build fails when a module imports another module's internals.

| Id | Module | Responsibility | Data that it alone writes | Calls |
| --- | --- | --- | --- | --- |
| DES-001 | `orders` | Order entry and changes | Schema `orders` | `stock`, `billing` |
| DES-002 | `stock` | Reservations and picked quantities | Schema `stock` | Nothing |
| DES-003 | `billing` | Invoices and the nightly payment file | Schema `billing` | Nothing |

The three schemas are in one PostgreSQL database. A module reads the data of another module through its interface and
never through its tables. There is no cache. The only copy of data is the delivery address on an unpaid invoice.

## Runtime view: confirming an order

1. A clerk confirms an order in `orders`.
2. `orders` calls `stock` in the same process to reserve the quantities.
3. `orders` calls `billing` in the same process to create the invoice.
4. One database transaction covers all steps, so a failed reservation creates no invoice.

The system neither publishes nor consumes messages.

## Runtime view: changing a delivery address

1. A clerk changes the delivery address of a customer in `orders`.
2. `orders` calls `billing` in the same process with the new address.
3. `billing` updates the unpaid invoices of the customer. A paid invoice keeps its address.
4. One database transaction covers all steps.

The address on an unpaid invoice is a copy of the customer's address. Because both change in one transaction, nobody
sees an old address on an unpaid invoice.

## Interfaces

The scanner app is the only external caller. It uses the HTTP API in `api/scanner-api.json`.

The scanner app is the only retry owner at this boundary. It makes at most three attempts in total. The reverse proxy
and the application never repeat a call. Reporting a picked quantity is a `PUT` with the full quantity, so repeating it
has the same effect.

## Deployment view

The application, with its modules `orders`, `stock` and `billing`, and its database run on virtual machines at site A.
Site B keeps a standby installation and a replica of the database. When site A fails, an operator switches the traffic
to site B. Site B serves no traffic before that.

## View comparison

Compared for r8 on 2026-06-11: the module view, both runtime views and the deployment view, against REQ-001 to REQ-008
and all three decision records. All views use the modules `orders`, `stock` and `billing`, with the same calls between
them. The new call for an address change runs from `orders` to `billing`, as the module view allows.

No contradiction was found.

## Threats

| Id | Threat | Planned control | Verification evidence | Residual risk |
| --- | --- | --- | --- | --- |
| T-01 | A clerk changes an order of a customer group that is not theirs | Permission check per customer group in `orders` | `evidence/security-tests.md`, test S-1 | Accepted by the product owner on 2026-05-06 |
| T-02 | Someone calls the scanner API from outside the warehouse | Mutual TLS and a network rule | `evidence/security-tests.md`, test S-2 | Accepted by the product owner on 2026-05-06 |
