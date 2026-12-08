# Security

Datekeeper is built for a **trusted home network**. Please read this before installing it.

## What to know

- **The password is off until you set one.** Without it, anyone who can reach the server can see and change
  everything. Set one under **Settings &rarr; Password**. The *Account* picker only filters what you see; it isn't
  access control.
- **How the password works.** It's one shared household password, stored as a salted scrypt hash. Each device
  signs in once and gets a random session cookie (HttpOnly, SameSite=Lax, Secure over HTTPS) that lasts 6 months.
  Changing the password signs out every other device, and after 5 wrong tries in a row the next ones are slowed
  down (up to 5 minutes apart). Forgot it? Run `scripts/reset_password.py` on the server.
- **What stays open with a password.** The sign-in page, scripts, styles and icons (no data in them), and the
  calendar export link, which works only with its own random key. Anyone with that link can read your events, so
  share it like a password; **Settings &rarr; Export calendar &rarr; Make a new link** cancels the old one.
- **Keep it private anyway.** The password is a second lock, not a reason to expose the app. Use it on your home
  network or a private network such as [Tailscale](https://tailscale.com/). **Don't port-forward it or put it on
  a public server.**
- **Secrets are stored in plain text.** Calendar feed links (Google's "secret address") and Canvas tokens are
  kept as-is in `data/calendar.db`, so treat that file and any backup of it like a password. On a shared
  computer, run `chmod 700 data`. The `data/` folder is git-ignored, so it can't be committed by accident.
- **What leaves your machine.** The Canvas token is only sent to the Canvas address you entered, and redirects
  aren't followed. Barcode numbers go to Open Food Facts. Photos are processed on your own server and never
  saved.
- **Uploads are checked.** Background pictures and scan photos are checked to be real images and are limited in
  size (10 MB and 15 MB).

## Reporting a problem

If you find a security issue, please report it privately through GitHub's
[**Report a vulnerability**](https://github.com/longbeoprovjp/Datekeeper/security/advisories/new) form rather than in
a public issue. Include the steps to reproduce it, and I'll reply as soon as I can.
