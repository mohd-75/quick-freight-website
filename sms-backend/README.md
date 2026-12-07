# Signed SMS consent webhook

Prepared for +1 844-611-2002. No deployment, public route, messaging service, or live sender is created by this source tree.

## Proposed deployment requiring owner approval

Run the WSGI app as a separate unprivileged systemd service in existing cloudflared LXC 100, whose Python 3.13 availability was verified. It listens only on 127.0.0.1:8797. Reuse that container's existing Cloudflare Tunnel with a new HTTPS hostname `sms.quickfreight.site`; no router forwarding or LAN listener is needed. The proposed public URL is `https://sms.quickfreight.site/twilio/inbound`.

The app exposes only that POST path. It validates the Twilio HMAC signature against a fixed HTTPS URL, expected account and destination number, and rejects unsigned requests. It has no subscriber-list or outbound-send API. The primary Twilio Auth Token must be provisioned privately into a root-owned environment file; it is never included in source or logs. Do not retrieve or transfer a live token before the owner approves this exact use.

This is a new public endpoint, so do not create its Cloudflare DNS/tunnel route without owner confirmation. No existing Proxmox, OpenCode, Hermes, voice or SIM routes need changing.

## Install outline after approval

1. Back up the cloudflared container and current tunnel ingress configuration using private storage. Inspect its actual free memory/disk before installation; the container is configured with 256 MB RAM and 2 GB disk.
2. Install the distribution's `gunicorn` package if absent. Create a system user/group `qf-sms` without a login shell.
3. Copy only `consent.py` and `webhook.py` to `/opt/qf-sms`, owned by root and not writable by the service user.
4. Create `/etc/qf-sms.env` from `environment.example`, mode 0600, root-owned. Supply the real account SID and primary Auth Token privately. Keep LIVE_SMS_ENABLED=false.
5. Install `qf-sms.service`, reload systemd, and start it. Verify an unsigned local POST receives 403 and no database endpoint exists. Keep service logs private and avoid logging request bodies.
6. Add the owner-approved tunnel hostname pointing to `http://127.0.0.1:8797` within LXC 100. Test public unsigned requests receive 403; valid signed synthetic requests must remain silent with the live switch off. Synthetic tests do not prove real carrier delivery.
7. Create a dedicated Twilio Messaging Service for this number, preserve/record any prior SMS configuration, enable Advanced Opt-Out, and set the incoming webhook to the URL above with HTTP POST. Review sender-pool changes and preserve voice configuration.
8. For Advanced Opt-Out, keep standard STOP keywords, use only START/UNSTOP for carrier opt-back-in, and do not intercept SUBSCRIBE or `YES <code>` before the app. Set START confirmation to identify Quick Freight and instruct the user to text SUBSCRIBE for shipment-program enrollment. Set HELP to identify Quick Freight and include team@quickfreight.site or +1 844-611-2002. The app records OptOutType but never duplicates a provider-generated reply.
9. Complete the truthful verification materials. Toll-free messages to US/Canada are blocked while restricted or pending; do not send test SMS or claim successful carrier tests before approval. Prepare proof of the intended customer-facing process rather than inventing customer conversations.
10. After Twilio approval and controlled launch approval, enable LIVE_SMS_ENABLED, update the website's pending notice accurately, and test with an explicitly authorized test phone. Verify actual incoming/outgoing messages, STOP/START, consent persistence and backup restoration before inviting customers.

## Behavior

- SUBSCRIBE creates a 24-hour challenge and returns the complete disclosure with a fresh six-digit confirmation code.
- `YES <code>` confirms only the current challenge and policy version. Bare YES, expired/replaced codes, and unrelated messages do not enroll anyone.
- STOP and standard opt-out synonyms revoke local consent immediately, even with LIVE_SMS_ENABLED=false. Carrier-managed STOP replies are not duplicated.
- After STOP, SUBSCRIBE and YES cannot reactivate consent. START/UNSTOP clear the carrier-block latch but do not themselves grant recurring-program consent; another SUBSCRIBE and confirmation are required.
- HELP identifies the business. With Advanced Opt-Out, Twilio sends that response and the app only records the event.
- MessageSid is unique in an atomic SQLite transaction. Repeated/concurrent deliveries are processed at most once and return empty TwiML. Tradeoff: if a successful response is lost in transit, the retry does not re-send it; the recipient must send the keyword again as a new message.
- Only keyword category, consent state, message SID, timestamps, challenge link, policy version, and sent enrollment disclosure are retained. Unrelated message text is not stored. The challenge code is stored only as a hash in current state; the consent disclosure record contains the original challenge text as evidence.
- The service implements enrollment replies only. Any future shipment sender must check confirmed consent, carrier suppression and verification status at send time; it must not bypass STOP using another sender.

## Private storage and backups

`/var/lib/qf-sms` is private to the service user; the SQLite file is mode 0600. Do not store runtime data in the public website checkout. Back up using SQLite's online backup API to an approved private backup location, with the same restricted ownership; protect backups as personal data. Test restoration without publishing records. The owner must choose retention periods and an off-container backup destination before production use.

## Validation performed

`python3 -m unittest discover -s sms-backend -v`

Fourteen tests passed on Python 3.11 in VM104 staging. They cover fresh/incorrect/expired/replaced confirmations, STOP and START, duplicate and concurrent delivery, policy changes, persistence and evidence, disabled mode, provider reply suppression, signature validation against Twilio's published fixture, request size/method/path restrictions, account/destination checks, and XML escaping. No live token or real customer records were used, no SMS was sent, and no port was opened.

## Costs and rollback

This proposal reuses existing compute and Tunnel; no new hosting subscription is requested. Normal Twilio number, SMS segment and carrier charges still apply when SMS is enabled. Enrollment prompts may use multiple SMS segments. Review actual current rates and authorize a test destination/spend limit before live tests.

Rollback: restore the recorded previous Twilio SMS routing; remove the newly added tunnel hostname; stop/disable only qf-sms.service. Preserve private consent/opt-out records and backups. Do not roll back or disable the existing cloudflared service or voice setup.

## Official references

- https://www.twilio.com/docs/usage/security
- https://www.twilio.com/docs/messaging/tutorials/advanced-opt-out
- https://www.twilio.com/docs/api/errors/30032
