# Security policy

## Reporting a vulnerability

Please report a security problem privately, not in a public issue, a Discussion or a pull request.

1. Open the repository's **Security** tab on GitHub and press **Report a vulnerability**. This creates a
   draft security advisory that only you and the repository's administrators can see. We can invite others
   to it, and we can write the fix in the advisory's private fork.
2. If you have no GitHub account, write to **admin@nanobyte.dev** instead.

Whichever way you use, please include:

- what is affected: the package and version (`dpkg -l | grep ps3`), the kernel (`uname -r`), or the file
  in the repository;
- what an attacker needs to start with (a local user, a game, a network peer, an upload to the server) and
  what they get;
- the steps that show it, as short as you can make them, with any proof-of-concept code;
- how you found it and whether anyone else knows about it;
- how you would like to be credited, or that you prefer not to be.

We will answer as soon as the maintainer sees the report, and tell you whether we agree that it is a
problem. Walnut is a small project run by volunteers, so we cannot promise a fixed response time, but a
report is never ignored. We would like to fix a problem before it is described in public, and we will
agree a date with you for that.

## What is in scope

- the kernel patches and the ps3rsx driver (ioctls, the command validator, memory handed to user space);
- Mesa and the other patched system libraries;
- root helpers, sudoers rules, maintainer scripts, systemd units and polkit and udev rules;
- the installer and the update path;
- the apt repository and the server behind walnut.nanobyte.dev, including what it accepts as an upload;
- the CI workflows and the publisher, for example a way to run a pull request's code with the signing keys.

Bugs in upstream software that we only repackage (Debian's own packages, a game's own code) belong to
their projects. If our packaging or a patch of ours makes the problem worse, that part is in scope.
The reviewer's checklist in [docs/SECURITY-REVIEW.md](docs/SECURITY-REVIEW.md) shows what we look for.

A PS3 running Walnut is a single-user home console, and some choices follow from that. A report that only
shows what a user with `sudo` on their own console can do is not a vulnerability.

## Which versions get fixes

Only the current Walnut release gets fixes. Older releases are frozen and get no backports; a console moves
on with `sudo apt full-upgrade`. The testing suite follows the main branch.
