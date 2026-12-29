# MZ Business Hub
## Product Requirements Document (PRD)

**Version:** 1.0 · **Date:** 29 December 2026  
**Status:** Proposed for approval · **Market:** Mozambique  
**Owner:** Product founder · **Stack:** FastAPI / PostgreSQL / mobile-first PWA

## 1. Product vision and business objectives

Provide Mozambican small and medium businesses with affordable digital infrastructure to publish an online store, manage inventory and orders, accept payments, and request last-mile delivery. A shared marketplace and courier network connect merchants and customers without requiring merchants to own vehicles or hire developers.

Initial geography: Maputo and Matola. Launch with a small verified service zone and expand only when delivery reliability and local economics are demonstrated. Product language: Portuguese (Mozambique); currency: MZN; timezone: Africa/Maputo.

### Success indicators (proposed pilot targets)

| Metric | Target by day 90 |
|---|---:|
| Paying active merchants | 50 |
| Verified courier partners | 5–10 |
| Completed deliveries per day | 20 |
| Monthly platform revenue at target volume | 47,500 MZN |
| Delivery completion rate | ≥ 95% |
| On-time delivery against quoted window | ≥ 90% |
| Merchant onboarding completion | ≥ 70% |

Track activation (published product within 7 days), monthly merchant retention, orders per active merchant, delivery acceptance time, failed deliveries, repeat customers, payment reconciliation exceptions, and contribution margin per delivery. The targets are hypotheses, not guarantees. At 50 merchants averaging 500 MZN and 20 completed deliveries/day at 150 MZN and 25% platform share over 30 days, revenue is 25,000 + 22,500 = 47,500 MZN, excluding pass-through driver funds and other revenue.

## 2. Users and permissions

| Role | Primary capabilities |
|---|---|
| Merchant owner | Manage business, settings, products, stock, orders, staff, subscription and deliveries |
| Merchant staff | Assigned catalog, stock, order and dispatch tasks; no owner-only billing or role administration |
| Customer | Browse stores, place orders, pay, view own tracking and report problems |
| Courier | View eligible offers, accept jobs, record pickup/delivery, view earnings and own history |
| Dispatcher | Verify couriers, assign/reassign jobs, monitor exceptions and manage service zones |
| Finance/support staff | Reconcile transactions, manage authorized refunds/disputes and support cases |
| Platform administrator | Manage merchants, plans, configuration, permissions and audit records |

A user may hold multiple merchant memberships. Each membership is scoped to a business. Platform roles are separate; elevated access must be explicit, least-privilege, and audited. Customers and couriers never gain merchant administration privileges by registration.

## 3. Scope and delivery priorities

**P0 — launch-critical:** accounts, merchant onboarding, tenant-scoped storefront and product catalog, stock, checkout and orders, manual external-order delivery requests, quote/dispatch, courier PWA, delivery tracking and PIN, admin/support, basic subscription enforcement, payment reconciliation, basic reporting, operational safeguards.

**P1 — after stable pilot:** marketplace discovery filters, automated mobile-money integration where approved, richer template customization, automated dispatch, notifications, customer order history, staff permissions, advanced reports (staff access may be owner-only until permissions are implemented). Payment and staff controls required for the chosen launch flows are P0.

**P2 — expansion:** multi-branch operations, custom domains, hotel/service bookings, restaurant modifiers, wholesaler pricing, native courier apps, bulk logistics, accounting integrations, advanced marketing. No full accounting suite, fleet purchase, escrow wallet, or complex website drag-and-drop editor in P0.

## 4. Experience and user journeys

**Merchant:** register → verify phone/email and business details → create store slug → choose template → add products → publish → accept order → prepare → request courier → monitor delivery → reconcile sale. Storefront at /s/{slug}; wildcard subdomain later after infrastructure verification.

**Customer:** open mobile storefront or marketplace → select products → review cart → provide phone, address, map pin and landmark → choose pickup or delivery → see total and quote → submit → pay via supported method → get order reference → track progress → confirm delivery.

**Standalone delivery:** merchant creates request for an external order → enters recipient/contact and collection/destination → package details → receives quote → confirms → dispatcher/courier accepts → proof of pickup → delivery PIN → settlement. No platform shopping cart required.

**Courier:** submit identity/transport documentation → admin verifies → go online → view offer and approximate route → accept → collect → enter pickup proof → navigate using map → confirm with recipient's one-time PIN → view earning.

**Exception:** no courier available, recipient unreachable, cancellation, damaged item or incorrect payment → create exception → dispatcher contacts relevant party → authorize retry, return, cancellation or refund according to policy → record outcome and reason.

## 5. Functional requirements

Use priority P0 unless explicitly marked otherwise. Each row defines a testable minimum. Permissions and validations apply server-side, not merely in the UI.

| ID | Requirement | Acceptance criteria |
|---|---|---|
| AUTH-01 | Registration and login | Verified contact; duplicate normalized phone/email rejected; valid session created after successful login; passwords hashed |
| AUTH-02 | Roles and tenant isolation | Merchant A cannot read/update any Merchant B resource through URL, form or API; revoked membership loses access |
| AUTH-03 | Account recovery | Expiring single-use reset token; resend and attempts rate-limited; token never logged |
| BIZ-01 | Merchant onboarding | Owner enters business name, contact, location and category; unique slug reserved; admin may suspend merchant |
| BIZ-02 | Publish storefront | Owner previews and publishes responsive catalog; unpublished store is inaccessible publicly; no code entry required |
| BIZ-03 | Plans and entitlements | Plan controls product limits and features; downgrade preserves existing data and blocks only disallowed new actions |
| CAT-01 | Product catalog | Add/edit/archive product with name, price, SKU, description, image, active flag; validate MZN price and image limits |
| CAT-02 | Inventory | Stock movements recorded; checkout reserves stock atomically; cancellation releases; fulfillment consumes it; no negative stock |
| CAT-03 | Search and browse | Public storefront lists only active products; search by product name; paginated results |
| ORD-01 | Cart and checkout | Server validates current prices and availability; one merchant per cart; quote and totals shown before final confirmation |
| ORD-02 | Orders | Create immutable item-price snapshots, contact, fulfillment method and unique reference; merchant accepts/rejects; customer has scoped tracking |
| ORD-03 | External orders | Merchant may create courier-only request with external reference and recipient details without creating a fake sale |
| ORD-04 | Cancellation | Validate status and authority; show reason/fees if applicable; release stock and initiate refund when owed; no silent deletion |
| PAY-01 | Payment methods | Pilot uses approved direct merchant payments/manual verification or authorized provider; payment marked verified only after evidence or provider confirmation |
| PAY-02 | Provider callbacks (when integrated) | Verify authenticity, amount, currency, merchant/reference and event uniqueness; duplicate callbacks create no extra ledger entries |
| PAY-03 | Reconciliation | Admin compares provider/manual evidence with orders; exceptions flagged; refunds recorded with approval and external reference |
| DEL-01 | Delivery quote | Validate service zone, origin/destination pin and package eligibility; distance/rate snapshot, expiry, total and payout shown |
| DEL-02 | Dispatch | Dispatcher may assign verified couriers; offers time out; only one courier can claim a delivery; rejected/unassigned jobs stay visible |
| DEL-03 | Pickup proof | Assigned courier can mark pickup only after acceptance; record timestamp and proof/reference; merchant sees state |
| DEL-04 | Tracking | Customer sees status, last update and estimated window; location only for active delivery when available; stale location clearly marked |
| DEL-05 | Delivery proof | Assigned courier submits valid single-use recipient PIN; attempts rate-limited; delivery and earning recorded once |
| DEL-06 | Failure/return | Courier selects reason; dispatcher handles resolution; delivered status cannot be set by ordinary edit; return proof recorded |
| DEL-07 | Courier earnings | Courier sees own completed jobs, estimated vs settled earnings, payout status and adjustments |
| ADM-01 | Merchant/courier verification | Admin records verification status and expiry; unverified/suspended courier cannot receive jobs |
| ADM-02 | Operational dashboard | Show outstanding orders, unassigned deliveries, exceptions, payment discrepancies and support actions |
| ADM-03 | Audit and support | Record actor, time, action, reason and resource ID for sensitive changes; support tickets link to relevant order/delivery |
| REP-01 | Basic reporting | Merchant sees own orders, sales and delivery costs by date range; admin sees aggregate revenue vs pass-through payouts |
| NOT-01 | Status notifications | Persist in-app notifications; operational status changes remain visible if SMS/WhatsApp fails; no unsupported promise of WhatsApp automation |
| MKT-01 | Shared marketplace | List published stores and products by category; link to merchant storefront; no cross-merchant cart in P0 |
| BIZ-04 | Advanced templates (P1) | Configure colors, logo, opening hours and predefined layouts; sanitize all merchant content |
| DEL-08 | Automated dispatch (P1) | Rank eligible online couriers by service zone and proximity; dispatcher can override with audit reason |

## 6. Delivery product specification

### Pricing policy (initial hypotheses)

All amounts in MZN. Rates are provisional and configurable by service zone, vehicle, effective date and distance band. Use road distance from a routing service rather than straight-line distance. If routing fails, allow a dispatcher-approved manual quote; never invent a distance.

| Road distance | Customer fee | Driver 75% | Platform 25% |
|---|---:|---:|---:|
| 0–2 km | 80 | 60 | 20 |
| >2–5 km | 120 | 90 | 30 |
| >5–10 km | 180 | 135 | 45 |
| >10–15 km | 250 | 187.50 | 62.50 |
| >15–20 km | 350 | 262.50 | 87.50 |

Above 20 km or oversized cargo: dispatcher quotation. Quote locks for a proposed 15 minutes; reprice before confirmation after expiry. Pickup deadhead, weight, waiting, return and remote-area surcharges require validation and up-front disclosure before use. No hidden charge. Store monetary amounts as integer centavos or fixed-scale decimals. Payout split always sums to collected delivery fee after explicit configured adjustments; no float arithmetic.

Vehicle eligibility: bicycle for short/light packages, motorcycle for primary service, car/van for bulky orders. Merchant declares weight, dimensions, fragile/perishable type and handling notes. Prohibit illegal goods and unsupported hazardous or temperature-sensitive shipments. Publish actual cargo limits after courier/operator validation.

### State machines

- **Order:** pending → accepted → preparing → ready → fulfilled. Terminal alternatives: rejected/cancelled. A delivery failure keeps order in an exception requiring resolution; it is not automatically fulfilled.
- **Payment:** unpaid → pending_verification → paid → refund_pending → refunded (partial refund tracked as amount); failed/expired may return to unpaid for a fresh attempt. Payment must be tracked independently from order status.
- **Delivery:** quoted → requested → offered → assigned → picked_up → in_transit → delivered. Offer timeout returns to requested. Before pickup, cancellation or reassignment is possible with authorization; after pickup use exception → retry or returning → returned; final cancellation or refund follows operator policy.
- **Payout:** pending → approved → processing → settled; failed returns to review. Corrections use compensating ledger entries.

Enforce transitions transactionally. Maintain timestamps and immutable event history. Delivery PIN must be random, expiring, hashed at rest, limited attempts, scoped to one delivery and never exposed to courier. Customer can receive it through a verified channel; support-controlled fallback requires identity checks and audit trail.

## 7. Monetization and billing

| Plan | Price/month | Entitlements |
|---|---:|---|
| Free | 0 | Profile, 10 products, listing and delivery requests |
| Starter | 350 | Website, 50 products, order management, WhatsApp contact link |
| Business | 750 | Unlimited products subject to fair-use, inventory, reports, staff accounts |
| Professional | 1,500 | Multiple branches, custom domain, advanced reports, priority support |

Only advertise features that are actually released. For plans containing deferred P2 features, wait to sell those entitlements or disclose a revised pilot package.

Billing: manual or approved provider-assisted subscription invoice, grace period (proposed 7 days), reminders, renewal, cancellation and controlled downgrade. Store billing periods and immutable invoice snapshots. Keep direct merchant product payments, delivery fees, platform fees, refunds and courier liabilities distinct. No storing customer mobile-money PINs or holding funds without verified authorization. Support settlement exports and reconciliation before automating payout. Marketplace sales commission of 3–5%, featured placement and setup fees are later optional experiments, not included in baseline revenue.

## 8. Interface specification

All interfaces are mobile-first, accessible and designed for low-end Android phones. Use Portuguese labels, MZN formatting, clear status badges and explicit loading/offline/error states. Desktop merchant/admin screens use a compact sidebar and responsive tables. Do not depend on GPS being available: allow typed landmarks and pin selection.

| Surface | Required screens |
|---|---|
| Public customer | Marketplace, store, product, cart, checkout, confirmation, tracking, support |
| Merchant | Onboarding, dashboard, products, stock, orders, delivery booking, delivery history, settings, subscription |
| Courier PWA | Verification, availability, offers, active job, navigation, pickup proof, PIN confirmation, earnings |
| Platform admin | Overview, merchant/courier approvals, dispatch queue/map, pricing/service zones, payments, settlements, support, audit |

Use open maps attribution; never expose unrestricted customer/courier location. PWA offline mode may cache static UI and local drafts but must show that actions are unsent. Do not claim checkout, acceptance or delivery completed until server acknowledgement; retry with idempotency keys. Background location is not reliable on every mobile browser; pilot supports foreground updates plus manual status.

## 9. Technical architecture

FastAPI modular monolith using Python, PostgreSQL, SQLAlchemy 2, Alembic, Pydantic, Jinja2 server-rendered HTML with HTMX/vanilla JavaScript, and a PWA service worker. Prefer async I/O for DB/provider operations; use bounded worker queues for external calls and CPU-heavy processing. Use Uvicorn behind an HTTPS reverse proxy; deploy one API service, PostgreSQL, and a separate worker. Redis optional for queue/cache later; durable PostgreSQL outbox plus worker initially keeps infrastructure low-cost. Use object storage for product images and restricted proof documents. Use configuration/environment secrets, not hardcoded credentials.

### Module boundaries

```text
app/
  main.py
  core/          # config, database, security, logging, permissions
  modules/
    identity/    # users, sessions, memberships
    merchants/   # onboarding, stores, plans
    catalog/     # products, stock ledger
    orders/      # cart, checkout, order lifecycle
    delivery/    # quotes, zones, dispatch, tracking, proof
    payments/    # providers, webhooks, reconciliation, refunds
    billing/     # subscriptions, invoices, entitlements
    settlements/ # courier liabilities and payout ledger
    support/     # disputes, notifications, audit
    reporting/  # scoped business and platform metrics
  templates/
  static/
  workers/
  migrations/
tests/
```

Each module owns its domain services, schemas, models and routes. Domain writes occur through service functions, with shared database transactions where consistency is required. Emit outbox events inside transaction; worker delivers retryable notifications and integrations with deduplication. Avoid unnecessary microservices. OpenStreetMap + OSRM or approved routing provider with appropriate usage terms; use licensed/hosted map tiles rather than assuming unlimited public endpoints. Integrate M-Pesa/e-Mola/mKesh only when commercial API access and settlement terms are confirmed.

### Core data model

| Entity | Key fields/relationships |
|---|---|
| User, Membership, Session | user ID, contact, password hash; merchant ID + role; session expiry |
| Merchant, Store, Plan, Subscription | owner, status, slug, settings; price, limits; billing period |
| Product, StockMovement, Reservation | merchant ID, SKU, price, quantity, reason, expiry |
| Order, OrderItem | merchant/customer, status, snapshot prices, quantity, total, fulfillment |
| Delivery, DeliveryQuote, DeliveryEvent | merchant, optional order, stops, package, fee, state, courier, timestamps |
| Courier, CourierDocument, Location | user, verification, vehicle, availability, restricted doc and coordinates |
| Payment, Refund, WebhookEvent | provider, reference, amount, currency, state, deduplication key |
| LedgerEntry, Payout | source, account/counterparty, amount, direction, status, reference |
| Notification, Outbox, AuditEvent, SupportTicket | recipient, event type, attempts, actor, resource, reason |

Use UUID identifiers; unique merchant+SKU/slug constraints where applicable, payment provider reference uniqueness, foreign keys and status checks; indexes on merchant/state/time and delivery zone/state. Include merchant_id in tenant-owned tables with explicit ownership predicates and composite foreign keys where feasible; public store access limited to published data. Sensitive contact/location/document data has restricted access and retention. Use migrations, not auto-create schema in production.

### Representative API contract

Version prefix /api/v1; JSON requests; documented OpenAPI; cookie session + CSRF for browser writes (or scoped token for approved API clients); standard errors with code, message, request_id. Pagination and filtering on lists. Apply authorization per resource and operation. Idempotency keys on order, quote confirmation, payment and delivery actions.

| Method/path | Purpose |
|---|---|
| POST /auth/register, /auth/login, /auth/logout | Identity |
| POST /merchants; GET/PATCH /merchants/{id} | Merchant onboarding/settings |
| GET /stores/{slug}/products | Public catalog |
| POST /merchants/{id}/products; PATCH /products/{id} | Product management |
| POST /products/{id}/stock-movements | Inventory adjustments |
| POST /orders; GET /orders/{id}; POST /orders/{id}/actions | Checkout, tracking, authorized transitions |
| POST /delivery-quotes; POST /deliveries | Quote and create standalone/order-linked delivery |
| GET /couriers/me/offers; POST /deliveries/{id}/accept | Courier offers and atomic claim |
| POST /deliveries/{id}/pickup; /location; /confirm; /exceptions | Assigned-courier actions |
| POST /admin/deliveries/{id}/assign | Dispatcher assignment |
| POST /payments; POST /webhooks/{provider} | Payment intent and verified callback |
| GET /merchants/{id}/reports; GET /couriers/me/earnings | Reporting |
| POST /admin/refunds; POST /admin/payouts | Authorized settlement operations |

Delivery quote input: pickup/destination coordinates and address, vehicle/package attributes, optional order ID. Response: quote ID, distance, breakdown, total, expiration and currency. Confirmation references quote ID; server revalidates merchant ownership, expiry, package eligibility and duplicate submissions. Status responses use server timestamps and explicit error codes (401, 403/404, 409, 422, 429, 503 as appropriate). No client-supplied final prices.

## 10. Non-functional requirements

| Area | Proposed acceptance target |
|---|---|
| Performance | p95 core API reads ≤ 500 ms and writes ≤ 1 s under pilot test load (excluding external provider time); 100 concurrent active users in staging |
| Low bandwidth | Core storefront initial compressed assets ≤ 250 KB excluding product images; lazy-loaded optimized images; retry-safe forms |
| Availability | Pilot monthly 99.5% target; visible maintenance and incident communications |
| Security | HTTPS, strong password hashing, secure HTTP-only sessions, CSRF, validated uploads, rate limits, least privilege, tenant isolation, secret rotation |
| Privacy | Collect minimal address/location/contact; grant courier only active-job access; restricted document storage; configurable retention, consent and deletion workflows |
| Reliability | Transactional order/stock/claim/delivery writes; duplicate callbacks and retries safe; external timeouts and backoff |
| Backup/recovery | Encrypted daily backups; restore test before launch; proposed RPO ≤ 24h and RTO ≤ 8h |
| Accessibility | Keyboard navigation, readable contrast, labeled forms, status text, accessible mobile controls |
| Observability | Structured logs with request IDs and no secrets/PINs; latency/error metrics, queue age, outbox failures and payment discrepancies alerts |

## 11. Test plan and release gates

Unit: price band boundaries (2, 5, 10, 15, 20 km), rounding, entitlement limits, order/dispatch transitions, PIN expiry and attempts, reservation release.

Integration: checkout race for last stock, two drivers accepting same delivery, repeated quote confirmation, duplicate/out-of-order payment events, mismatched amount, refund reconciliation, failed routing, worker retry, access control across tenants and staff roles.

End-to-end: publish store → place order → merchant accepts → verified payment or approved pay-on-delivery process → prepare → assign → pickup → PIN → settlement record; standalone WhatsApp delivery; cancellation before pickup; failed delivery → return/refund; expired quote; offline retries on Android.

Launch gates: all P0 acceptance criteria and critical journeys pass; zero unresolved critical/high security defects; restore tested; admin/driver support procedures rehearsed; rate and payment reconciliation verified; actual driver payout economics tested; payment provider approval, courier licensing and insurance confirmed or licensed partner contracted. Do not launch commercial delivery or integrated payments before the relevant operational/legal gates are satisfied.

## 12. Development roadmap

| Phase | Days | Deliverable / exit gate |
|---|---|---|
| 1 Foundation | 1–15 | Repo, CI, DB migrations, accounts, tenancy, merchant onboarding, published store |
| 2 Commerce | 16–30 | Products, reservations, cart, orders, basic reports; commerce E2E passes |
| 3 Logistics | 31–45 | Quotes, manual dispatch, courier PWA, tracking, exceptions, PIN; concurrency tests pass |
| 4 Monetization | 46–60 | Subscription, verified payment workflow, ledger, payout reconciliation, notifications, admin |
| 5 Closed pilot | 61–90 | Test with verified merchants and couriers, measure KPIs, incident process, fix defects |
| 6 Expansion | After pilot | Automate dispatch/payments, higher plans, new regions, reservations and native apps |

Days are planning estimates, not delivery commitments. Sequence payment/provider and courier partner approval work in parallel with development. Use versioned migrations, automated tests, staging, and rollback procedures for each release.

## 13. Risks, dependencies and open decisions

- **Legal / operations:** Confirm BAU, NUIT, taxes, courier licensing with INCM, commercial insurance, driver agreements, data protection, customer complaints and refund policies through qualified local advice. No legal conclusion is assumed here.
- **Payments:** Confirm supported providers, commercial credentials, webhook security, settlement timing, cost and refund mechanism. Decide whether licensed operator or merchant collects delivery fees. Do not build a stored-value wallet in MVP.
- **Demand and unit economics:** Validate merchant willingness to pay, pickup distances, waiting/return policy, commission fairness, fuel and vehicle costs. The startup budget of 20,000 MZN and monthly fixed cost of 12,000 MZN are business-plan estimates excluding unverified expenses.
- **Service reliability:** Begin with small pilot zones, backup courier capacity, manual dispatch, support and clear failure handling; define service hours and SLA by zone.
- **Data and location:** Confirm document retention, customer contact masking, GPS consent and accessible non-GPS address options.
- **Founder decisions required:** legal trading name, exact launch zone, partner vs independent courier structure, pricing/weight limits, cancellation/refund schedule, payment collection model, support hours, subscription grace period, and domain/branding.

## 14. Definition of done

A feature is complete when its acceptance criteria pass, role and tenant permissions are tested, edge cases and failures are handled, UI works on mobile, documentation and migrations are current, telemetry excludes secrets, and the product owner accepts it in staging. The MVP is complete only when the legal and operational readiness gates in Section 11 are satisfied.

**Source basis:** MZ Business Hub Business Plan from this conversation. This PRD intentionally changes the backend from Flask to FastAPI at the user's request. It adds proposed technical specifications, priorities, controls and test targets that require founder approval; it does not claim that third-party integrations, licenses, costs or forecasts have been verified.
