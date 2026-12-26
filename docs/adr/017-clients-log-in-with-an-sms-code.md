# ADR 017: Clients prove their phone with an SMS code, and the phone is remembered

Status: accepted (2026-12-25)

## Context
The salon has to know that the phone number of an online booking is real: reminders go there, and
limits against repeat bookings and no-shows count per number. The client should not have to create an
account to book a manicure. Every SMS costs the salon about 0.17 PLN.

Options:
1. An account with a phone and a password, as in Beautymanago. Registration and a forgotten password
   need an SMS anyway, and the app has to protect passwords that people use elsewhere too.
2. An SMS code at every booking. Simple, but every booking costs one more SMS and one more step.
3. An SMS code the first time on a device, which is then remembered.
4. Google or Apple sign-in. It does not prove the phone number.

## Decision
Option 3, without a password.

**The code**
- `PhoneCheck` holds the number, the code's hash, the number of tries, the expiry and the booking it
  created. Six digits, valid for 10 minutes, 5 tries. Rows are deleted after 30 days.
- It is sent directly from the request, not through the outbox (ADR 011), whose beat runs every
  5 minutes. It goes at any hour, because the client is waiting for it.
- Cloudflare Turnstile runs before a code is sent. Polish numbers only, 3 codes per number in an
  hour, a limit per IP address and a daily cap per salon.
- The answer is the same for a known, an unknown and a blocked number.

**The remembered phone**
- After a correct code the browser gets an HttpOnly, Secure, SameSite=Lax cookie on the public host,
  for one salon. `RememberedPhone` holds the hash of its random token (at least 128 bits), the
  number, the client's card and the last use. It ends 6 months after the last visit to the page.
- "Wyloguj" deletes the row, not only the cookie. Without "Zapamiętaj mnie na tym telefonie" the
  proof ends with the browser session, after 30 minutes at most.
- It gives access to her name, her number and the visits booked online from it, to booking and to
  cancelling. Never to the alert, notes, forms, treatment records or visits booked in the salon.

**The link in messages**
- The link to one visit carries a signature calculated from the visit and a secret key, after the
  `#`, so it does not reach server logs. Every message can build it again. It stops working when the
  visit starts. Opening it only shows the visit; cancelling is a separate confirmed step, so a link
  preview cannot cancel anything.

## Consequences
- A returning client books without a code and costs only the confirmation SMS.
- Whoever holds her unlocked phone or takes over her number sees her online visits and can cancel
  them. Whoever gets the forwarded link can do the same with that one visit. This is accepted because
  no health data is behind it. Payments or forms online would need a stronger login.
- When the salon changes a client's number, the devices remembered for the old number stop working.
- A shared family phone remembers one person; the other one uses "To nie ja, wyloguj" and a new code.
- Google or Apple sign-in can be added later as another way to be remembered.
