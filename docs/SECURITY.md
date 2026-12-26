# Security

**On your own laptop** there is nothing to set up. Only that computer can open
CryoPit, and your pits never leave it unless you copy them.

The one thing to know: `CRYOPIT_HOST=0.0.0.0` opens CryoPit to everyone on the
same network, with no password. Use it only on a network you trust.

The rest of this page is for IT staff who run CryoPit for a team, behind an
institution's sign-in, where each person sees only their own pits.

## Behind single sign-on

CryoPit never handles passwords. A reverse proxy signs each person in and
passes on a stable identifier in a header (`CRYOPIT_AUTH_HEADER`, by default
`X-Remote-User`). That identifier owns every pit the person archives, and
CryoPit shows and changes only that owner's pits. Set
`CRYOPIT_TRUST_PROXY_AUTH=true` only when the proxy:

1. signs in every request except the health checks;
2. removes any copy of the header the browser sent;
3. adds the verified identifier;
4. is the only way to reach CryoPit;
5. serves HTTPS and applies the institution's session rules;
6. limits request rates across all servers.

Use an identifier that never changes, such as a subject or employee ID, never
a display name or an email. A missing, blank, malformed or oversized identity
gets `401`. This mode also needs a stable `CRYOPIT_SECRET_KEY` of at least 32
characters. Setting it up: [DEPLOYMENT.md](DEPLOYMENT.md).

There are no supervisors, administrators, teams or shared campaigns yet
([FUTURE_WORK.md](developer/FUTURE_WORK.md)). Staff who need every pit bring them
[into one list on another computer](DEPLOYMENT.md#everyones-pits-in-one-list), or
query a read-only copy of the database, such as a restored backup, never the
live one.

## On one laptop

With `CRYOPIT_TRUST_PROXY_AUTH=false`, every request is `CRYOPIT_DEV_USER`
(`local`), and an identity header is ignored. Anyone who can reach a laptop
opened to the network (`CRYOPIT_HOST=0.0.0.0`) can reach every pit on it, and
CryoPit warns of this when it starts. `CRYOPIT_ENABLE_EDIT=false` hides the
pit list and stops anyone reopening, changing, deleting or sending an archived pit.

**The backup folder** runs only here, never on a server where people sign in. Its
place can be chosen only in a browser on the laptop itself; other devices see
neither its drives nor its folders. Anyone who can open the drive or the cloud
folder can read the pits in it. A folder from someone else is not trusted: every
name, size and version in it is checked, and each pit goes through the same checks
as a transfer.

## What CryoPit checks

- **CSRF.** A request that changes anything needs a token tied to its owner,
  valid for 12 hours by default (`CRYOPIT_CSRF_TTL_SECONDS`). An open page
  fetches a fresh one from `GET /api/csrf-token` (same origin only, never
  cached) when its token is over 10 minutes old or refused as expired, so a
  page left open in the field keeps working.
- **Cross-site requests** the browser marks as such are refused.
- **Host names.** CryoPit answers only to `localhost`, IP addresses and the
  names in `CRYOPIT_ALLOWED_HOSTS`, so a web page that points a name of its
  own at this computer (DNS rebinding) cannot use it.
- **Sizes.** Request bodies and each file have limits.
- **Rates**, per owner and kind of request, in each process
  ([the limits](CONFIGURATION.md#access--identity)). A refused
  upload stays in the browser and retries by itself after `Retry-After`; a
  refused preview keeps the figure on screen and redraws later. The limits
  are keyed by owner, not address, so people behind one proxy do not share
  them; several processes or servers multiply them, so limit rates at the
  proxy too.
- **Headers** against framing, MIME sniffing and referrer leaks, with
  permissions, robots and Content Security Policy headers, and optional HSTS
  (`CRYOPIT_ENABLE_HSTS`) for HTTPS-only servers. The policy still allows
  `'unsafe-inline'`, because the page uses inline handlers and styles.
- **Errors.** An unexpected one returns a generic message and a request ID.
- **Files.** Names, paths, ZIP members, contents (by signature) and ownership
  are checked, and changes wait while a backup or an import needs the data to
  stand still.

## Storage

Archiving a pit and publishing a photo take one lock,
`exports/.locks/storage.lock`, so an upload cannot land in a pit folder that
a re-archive is renaming: the upload re-reads the folder under the lock and,
if it changed, the browser sends it again. Backups take the same lock. On
Linux and macOS, `flock` extends it to the backup and transfer commands; on
Windows and some network disks it covers one process only, and CryoPit warns
of this. Either way, run one CryoPit per data folder.

Files are flushed before they are published, and folders after a rename or
delete, where the platform allows; CryoPit warns once where it does not. All
such work is journaled, so an interruption is recoverable, but without
flushing a power cut is riskier.

## Pits from a file

A pit that arrives in a file, by email or on a drive, is untrusted. Before changing
anything, CryoPit refuses unsafe paths, links, encrypted or duplicate members,
undeclared files, oversized contents, checksum mismatches, invalid IDs, broken
revision chains and photo lists that do not match.

A checksum proves that a file is intact, not who made it. Add pits from people you
know. On a server they belong to the person who adds them, or to the `--owner` of the
command; the owner named in the file is kept only as history. Adding pauses other
changes, and checks again before it writes.

**A copy that is sent holds the whole pit:** its place and its people, its
photographs with the time and place a phone put in them, and every earlier version.

## Testing

`bash tests/run_all.sh` includes two users, Alice and Bob, each trying to
find, open, change, attach to, copy and recover the other's pits by
their IDs. Run it on the server's own Python before going live.
