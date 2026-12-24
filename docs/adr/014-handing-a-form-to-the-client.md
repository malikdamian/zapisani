# ADR 014: Handing a form to the client

Status: proposed (2026-12-24)

## Context
The client fills in and signs her form in the salon, on whatever device is there: her own phone or
the phone, tablet or laptop that staff work on. On the salon's device she must not get to the
calendar or to other clients. On her own phone there is no account and nothing is installed.

Options:
1. Paired signing tablets, each with its own login. The salon would have to buy and set them up.
2. Hide the rest of the app in the browser while the form is open. A reload, "back" or a typed
   address would bring the app back.
3. The server decides what a browser may open while a form is waiting for a signature.

## Decision
Option 3, with one `SigningSession` per visit that ends after 30 minutes, when it is signed or when
staff cancel it.

**On this device**
- The login's session points to the signing session. While it does, a middleware answers 423 to
  every address except the form and the unlock. The app shows the form whenever it gets a 423.
- The salon's PIN unlocks it (4 to 6 digits, stored hashed). After five wrong tries only the
  person's own password does. The lock stays after the form is signed, cancelled or expired.

**On another device**
- The QR code holds `FRONTEND_URL/karta#<token>`. The token is random, at least 128 bits, and
  stored hashed. The part after `#` is not sent to the server when the page opens, so it stays out
  of server logs.
- The page exchanges the token for an HttpOnly cookie that works only for this form. The token
  works once; a second browser is told that the code was used. "Pokaż nowy kod" ends the previous
  token and cookie.
- When that browser is also logged in to the app, its login is locked as above.
- The code is drawn in the browser. The link never goes to an outside service.

## Consequences
- No devices to pair and no list of them: a second tablet of the salon scans the same code.
- The lock is on the server, so every new endpoint is closed to a client without extra work. Tests
  go through all addresses.
- The client's phone must reach the app's address. With `localhost` the dialog says so and leaves
  "Na tym urządzeniu".
- Whoever photographs the code before the client scans it could open the form. It has her first
  name, her treatments and her previous answers, so staff show it only to her. The client then sees
  that the code was used, and staff replace it.
- Closing the browser does not unlock the device: the PIN is needed even after a form that nobody
  finished.
