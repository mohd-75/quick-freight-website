# SMS pages: owner review and launch checklist

These drafts do not activate Twilio messaging or constitute verification approval.

## Owner review before publishing
- Confirm the program belongs to Quick Freight Logistics LLC and uses +1 844-611-2002.
- Confirm shipment-only messaging, optional consent, support at team@quickfreight.site, and the mobile-information/consent non-sharing commitments match business practices.
- Confirm the privacy description of GitHub Pages, Cloudflare, Web3Forms, external resources, Twilio, carriers, operational sharing, and retention is accurate.
- Review the policy text before publication; the dates must reflect the actual published policy.
- Existing freight quote forms and call routing are unchanged.

## Public URLs after merging and deploying
- https://quickfreight.site/sms-terms/
- https://quickfreight.site/privacy-policy/
- https://quickfreight.site/sms-updates/

## Messaging is not implemented by these static pages
The signup page deliberately says enrollment is not open. Do not submit its planned flow as proof of an already functioning campaign.

1. Configure the Twilio number's messaging handler separately. Do not assume 3CX voice/SIP trunking processes SMS.
2. Implement SUBSCRIBE -> pending consent -> YES -> confirmed consent.
3. Store the phone number, timestamp, disclosure version, enrollment source, and confirmation. Keep opt-out/suppression records.
4. Implement single-step STOP and standard opt-out keywords, one final opt-out confirmation, and HELP with business contact details.
5. Ensure repeat keywords, stale YES replies, STOP while pending, and retries cannot accidentally enroll someone or send duplicate replies.
6. Use a controlled test environment until Twilio permits actual toll-free messaging; do not promise unverified toll-free texts will be delivered.
7. When approval and activation sequencing is ready, replace the pending notice and planned labels with truthful launch-state instructions. Do not fabricate a customer conversation or claim tests not performed.
8. Capture the published signup notice, host that screenshot publicly without customer data, and provide its HTTPS URL in the opt-in proof field. Check the screenshot and both policy URLs without signing in.
9. Complete owner-approved Twilio verification and verify the approval status before sending shipment messages.
