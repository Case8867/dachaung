# Unified User Account and One-Way Family Binding

Date: 2026-11-16

Status: Approved design; awaiting document review before implementation.

## Context

The mini program currently treats `elder` and `family` as separate account roles. The family page only shows configured patients and its invite action is a placeholder. The service has no persistent account directory or binding-request model. The record detail page exposes a sharing entry even though record storage and grants are not implemented.

The product should have one user experience for older adults and relatives. A user may bind another account and, after that person accepts, book companion care for that person. The binding must not expose the other person's medical records.

## Goals

- Use one `user` role for all non-guide accounts and preserve the separate guide workbench.
- Support active binding through a verified phone number or a time-limited QR/invitation code.
- Require the target account to accept each binding request.
- Grant appointment-on-behalf permission only from the requester to the accepted target.
- Keep medical records private to the account that owns them; remove record-sharing UI and API contract.
- Remove user-facing notices that label the experience as local simulation.

## Approaches Considered

1. **Directional request with target approval (chosen).** Each confirmed request grants the requester permission to book for the target. It matches the requested one-way permission and works across devices with server persistence.
2. **Symmetric family link.** Both accounts gain booking permission after one approval. This grants more authority than requested.
3. **Client-only relationship state.** It is quick to prototype, but cannot support cross-device requests, confirmation, or revocation.

## Account and Binding Model

All ordinary accounts use role `user`; `guide` remains separate. During login, legacy `elder` and `family` values are normalized to `user`. Role and permissions remain server-controlled. Existing configured family patient entries that do not map to authenticated accounts are not silently promoted to bindings; operators must map them to account IDs or users must create a new binding.

The server keeps a persistent account directory keyed by the existing stable user ID derived from the WeChat OpenID. It stores the display name, role, and an HMAC-SHA-256 lookup hash of a verified phone number normalized to country code plus digits. Raw phone numbers are not returned from lookup APIs. Phone verification uses the WeChat `getPhoneNumber` code exchanged by the server; exact phone lookup is rate-limited and returns only the minimum identity data needed to confirm a request. A dedicated `PHONE_LOOKUP_SECRET` is required to create or search phone hashes; phone binding fails closed when it is not configured.

A user can also generate a short-lived invitation QR code. The opaque invitation token is stored hashed, expires after 15 minutes, and can be redeemed once. Scanning the QR identifies the target account; it does not create a binding by itself.

Binding flow:

1. User A looks up user B by verified phone or scans B's invitation QR/code.
2. A submits a binding request. The request is recorded as pending and shown in B's incoming requests.
3. B accepts or rejects. On acceptance, the relationship becomes active in the A-to-B direction only.
4. A may then select B as the patient for an appointment. B does not thereby gain permission to book for A.
5. To reverse the permission, B submits a separate request to A. Either participant may revoke an active relationship; revocation prevents new proxy bookings but does not cancel existing orders.

Duplicate pending or active requests are rejected. Rejected, expired, or revoked requests may be followed by a new request. Request creation, phone lookup, invite generation, and acceptance are rate-limited.

## Appointment and Privacy Rules

`GET /patients` returns the authenticated user's own account plus targets in that user's active outgoing bindings. The service derives a target's display name from its account record and ignores a client-supplied patient name. `POST /orders` accepts `self` or an account ID with an active outgoing binding. Orders remain owned by the account that created them, matching the current family-booking ownership model; the target does not gain access to the requester's account or orders.

Medical records remain account-owned. Binding does not grant record access. Remove the record-sharing page, its entry point, and grant/revoke client calls and API contract. Do not add a sharing endpoint. Existing record endpoints must remain scoped to the authenticated owner. Reminders also remain account-owned; binding does not share reminders.

## Mini Program Experience

- Home and account pages use the same user wording and features regardless of age or family relationship.
- The old family page becomes a binding center with sections for outgoing bindings, incoming requests, and pending outgoing requests.
- The binding center supports verified-phone lookup, QR scanning, showing the current user's expiring binding code, accept/reject, and revoke actions.
- Booking offers self and active outgoing binding targets. Existing guide-only pages and actions remain unchanged.
- Remove the elder/family role switch. Any local role selector used for guide-workbench testing may only distinguish `user` and `guide`.
- Remove visible notices and action labels that say data or behavior is local simulation/demo. Keep factual development-mode details in technical documentation.
- Remove the record-sharing page from app routes and remove the share button from record details.

## Service and Storage Changes

Add persistent `users`, directional `bindings`, and expiring `binding_invites` tables. Store binding state (`pending`, `active`, `rejected`, `revoked`) and timestamps. The invite token and normalized phone lookup value are stored as keyed hashes. Existing hashed user IDs remain stable, so existing order ownership is preserved. `PHONE_LOOKUP_SECRET` is a new server-only setting and is never returned to the mini program.

Add authenticated service operations for:

- verifying and saving the account's phone through a WeChat phone-number code;
- exact lookup by a verified phone;
- creating and redeeming one-time binding invitations;
- listing incoming/outgoing requests and active relationships;
- accepting, rejecting, and revoking a directional binding.

The mini program calls these through its API/store layer. QR generation uses the WeChat mini-program-code API with the existing AppID/AppSecret configuration. Server tests inject provider responses; live phone and QR calls require configured WeChat credentials and a registered mini-program page.

## Compatibility and Migration

- Normalize legacy `elder` and `family` roles at login and when reading an unexpired legacy session.
- Keep guide accounts, guide orders, and guide permissions unchanged.
- Preserve existing order records and their creator ownership.
- Do not infer a target account from a configured family member's display name. Legacy configured patients need an explicit account-ID mapping or a fresh accepted binding before they can be selected for new proxy bookings.
- Remove stale API documentation for family invitations and record grants; document the new binding and phone-verification contracts.

## Verification

Server tests must cover role normalization, verified-phone lookup, invitation expiry and one-time use, duplicate requests, accept/reject/revoke transitions, directional booking permission, self-booking, and denial of unrelated patient IDs. Tests must also prove that binding does not enable record access or record grants. Mini program checks must verify unified role labels, binding controls, removal of record-sharing navigation, and absence of local-simulation annotations in user-facing markup.

Run the existing Node test suite, project validator, WXML checker, and HTTP smoke test. Real WeChat phone verification and QR generation cannot be confirmed without configured credentials; provider calls will be covered with test doubles.

## Out of Scope

This change does not deploy the service, configure production WeChat credentials, add medical-record upload or persistent storage, add payment, or change guide review and settlement workflows. Existing record reads remain scoped to the signed-in account, and no record-sharing capability is retained or introduced. Any later storage implementation must keep an owner account ID on each record and provide no cross-account grant path.
