# Future work

## Add from a file

Pits will often come by email. Today someone saves the ZIP in **CryoPit backup** and
then presses **Add** ([how](../MERGING.md#by-email)). A button on Home could take the ZIP
straight from Downloads and put the pit in the database and in `exports`.

To settle:

- **The ZIP from Download.** It is the one people will send without thinking, and it
  cannot be added: the pit's record and history are not in it. It could carry them once
  the pit is archived. Until it does, the button has to say so, and what to send instead.
- **What it takes.** One pit, several at once, a laptop's whole folder as one ZIP, and
  perhaps a pit that Safari has unpacked.
- **On a server where people sign in.** The pits would belong to whoever is signed in,
  so people could bring in their own, without the command for the server. Uploads that
  large need a limit, here and in the proxy.

## A phone app for the field laptop

Today a phone uses CryoPit in its browser: the laptop opens CryoPit to the
team's Wi-Fi (`CRYOPIT_HOST=0.0.0.0`) and shows an address to type in. An
app could find the field laptop on the network and open CryoPit on it, with
nothing to type.

To settle:

- **Finding the laptop.** It could announce itself on the local network
  (Bonjour), or show a QR code for the app to scan.
- **Trusting the phone.** Pairing once, with that QR code for example, would
  let CryoPit refuse other devices on the network, which today can reach
  every pit.

## Filling in the location

Latitude and longitude are typed by hand today. In the order worth trying:

- **Paste both at once.** `39.0317, -108.0629`, as CalTopo and other map apps
  copy it, pasted in Latitude fills both fields.
- **From a photo.** A phone can store where a photo was taken inside the photo.
  CryoPit could offer that place when one is attached. It needs no signal. To
  settle: which phones and browsers pass the place on.
- **A Use my location button.** The phone's own GPS, averaged for about half a
  minute, would fill in the coordinates and the GPS uncertainty. Browsers allow
  it only on a secure page (HTTPS) or on the computer that runs CryoPit, so a
  phone on the laptop's Wi-Fi needs a certificate or the phone app first. A
  laptop without a GPS guesses from Wi-Fi, which can be far off, so CryoPit must
  show the uncertainty and refuse a poor one.
- **From a GPS receiver**, by GPX file or plugged into the laptop.

## Roles and shared access

Each signed-in person sees only their own pits. Supervisors who need every
pit can query a read-only copy of the database. Shared access would add:

- **Roles:** people who keep their own pits; supervisors who read a
  campaign's pits; administrators who manage recovery, access, and handing
  pits over.
- **Permissions checked on the server**, such as `pit:read-own`,
  `pit:read-assigned` and `recovery:manage`, rather than role names checked
  throughout the code.
- **Campaign memberships.** Pits already point to a campaign record, but
  anyone can create a campaign by typing its code, so membership must be
  recorded on the server, never inferred from the text.
- **People** recorded when they first sign in, keyed by their SSO
  identifier; roles from SSO groups, CryoPit's own assignments, or both.
- Handing pits over when someone leaves, a log of reads and changes across
  owners, and a plan for an institution that changes its identifiers.

## Field transfer

Signed transfer files, an import page for administrators, tools for
resolving conflicts, and a way to carry deletions. Not two-way sync without
a new design for conflicts and permissions.

## The page

Move inline handlers and styles into files, so the Content Security Policy
can drop `'unsafe-inline'`. Keep testing browsers in the field: offline
storage, HEIC, storage quotas, recovery after a restart, managed browsers.

## Before an institutional launch

The institution checks its own sign-in gateway, header mapping, TLS,
logging, monitoring and restore drill, and tries real loads: many users,
large archives, long photo queues, and browsers' storage limits.
