# Security

Rewind lets you browse and restore earlier versions of files in your home
folder from Btrfs/Snapper snapshots. Snapshots are readable only by root, so
Rewind includes a small privileged helper. This document describes what that
helper guarantees, what it deliberately does not, and how to report problems.

## Threat model

**Protected against**

- **Other local users.** You can read only your own home folder as it was in
  each snapshot, with the permissions files had at that time. You cannot
  reach other users' homes (current or historical), root-only files, or
  anything outside your home in the snapshot.
- **Sandboxed programs running as you.** Programs that are deliberately
  restricted from your home folder must not gain it through the helper. The
  helper refuses callers that run with *no-new-privileges* or under a
  *seccomp* filter, which is how Flatpak and bubblewrap, firejail, Snap and
  systemd-sandboxed services mark their processes. If a caller's status
  cannot be checked, it is refused.
- **Hostile file names and contents** in your own snapshots (for example from
  an extracted archive): names are displayed as plain text, paths never
  follow symlinks or `..`, restores never overwrite anything silently, FIFOs
  and devices are never opened, and diffs have bounded cost.
- **Denial of service against the helper** by local users: workers cannot be
  signalled by callers and are killed after a few seconds, and the helper
  never waits on an authentication prompt.

**Not protected against**

- **Malware already running unconfined as you.** It can read your current
  files directly and could tamper with Rewind or your session to obtain your
  history too. No design short of not running such malware prevents this.
- **AppArmor- or SELinux-only confinement.** A program confined only by a
  mandatory access control profile, without no-new-privileges or seccomp, is
  not recognised as sandboxed. If your system relies on such confinement,
  require a password (below).
- **Root.** Anyone with root can read all snapshots anyway.

**The search index**

Searching builds an index of file and folder *names* (with their sizes and
modification times, never contents) from your home folder and its snapshots,
in `~/.cache/rewind/search-v3.sqlite`. It is created readable only by you,
in a folder only you can open, and hidden folders are not indexed. Names
seen only in snapshots that Snapper has since removed are dropped the next
time you search. Deleting the file is always safe; it is rebuilt on the next
search.

## How the helper works

- Activated on demand over the system D-Bus; exits when idle. Each call is
  authorised by polkit against the caller's bus name, and the caller's user
  and process come from the bus (with a process handle, so a reused PID
  cannot be mistaken for the caller), never from arguments.
- The Snapper configuration is chosen from the caller's home directory in the
  account database. The only input taken from the caller is a snapshot
  number. `<subvolume>/.snapshots` must be a root-owned subvolume that nobody
  else can write to.
- Root is used only to pass the root-only `.snapshots` directory. The
  caller's home inside a snapshot is opened by a worker that has switched its
  filesystem identity and groups to the caller's, using `openat2` with
  `RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS`; it must be a directory owned by the
  caller, in a read-only snapshot.
- The caller receives the root of a detached, read-only, nosuid, nodev,
  noexec bind mount of that directory, so `..` cannot climb out of it. The
  helper never reads file contents for the caller.
- The systemd unit runs with a minimal capability set, a system-call
  allowlist, a read-only view of the system, no network and other hardening
  (`systemd-analyze security rewind-helper` rates it 2.3, "OK"; the remaining
  exposure is what reading snapshots inherently requires).
- Everything else, including restoring files, runs in the unprivileged app.

## Requiring a password

By default, people at the computer (active local sessions) need no password,
and inactive or remote sessions are refused. To require the user's own
password, add a polkit rule such as
`/etc/polkit-1/rules.d/50-rewind.rules`:

```js
polkit.addRule(function(action, subject) {
    if (action.id == "io.github.jeffmarder.Rewind.browse-home-history" && subject.active && subject.local)
        return polkit.Result.AUTH_SELF_KEEP;
});
```

*Note:* the Rewind app does not yet show the password prompt itself, so with
this rule it currently reports history as unavailable. Interactive
authentication is planned.

## Reviews

An independent security review of the helper and the app was carried out on
2026-12-01. Its findings, including a denial of service against the helper,
rich-text injection through file names and several hardening gaps, were
fixed, with regression tests for each.

## Reporting a vulnerability

Please report security problems privately by email to
jeffmarder@fastmail.com rather than in a public issue. Include the Rewind
version or commit, what you found and, if possible, steps to reproduce it.
You will get an acknowledgement, and a fix will be coordinated with you
before details are made public.
