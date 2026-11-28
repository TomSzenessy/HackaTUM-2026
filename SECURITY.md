# Security policy

<!-- index: design | Vulnerability disclosure and security contact | A vulnerability or security-sensitive change is involved. -->

This policy covers checkGPT (`TomSzenessy/HackaTUM-2026`): an offline Python
analysis engine (`engine/`), checkGPT Studio (`studio/`, the primary UI, served by a
local HTTP server bound to `127.0.0.1:4177`), and the deprecated static React viewer
(`web/`). Neither UI has user accounts or secrets of its own; Studio reads the operator's
`.env` for optional model calls.

- **Private security contact:** https://github.com/TomSzenessy/HackaTUM-2026/security/advisories/new
- **Private reporting route:** https://github.com/TomSzenessy/HackaTUM-2026/security/advisories/new (GitHub private vulnerability reporting)
- **Response owner:** TomSzenessy (repository owner)

## Reporting a vulnerability

Do not open a public issue for an unpatched vulnerability, exposed secret,
personal-data incident, or exploitable dependency. Use GitHub private
vulnerability reporting for this repository at the link above, or contact the
repository owner `TomSzenessy` through GitHub. Do not send secrets (including
the contents of your `.env`) in a report.

Include a minimal description, affected version/commit, reproduction only in a
private channel, impact, and suggested mitigation. Do not include real secrets,
tokens, personal data, or destructive proof-of-concept instructions.

## Response expectations

The project owner is responsible for triage severity, containment, affected
versions, remediation, coordinated disclosure, and customer/regulatory
notification decisions. This file does not promise a response time or certify
compliance. Record verified remediation in the issue and regression suite; keep
the public issue free of exploit detail until disclosure is safe.

For a private fix's public pull request, use only the non-sensitive maintainer
attestation described in the PR template (`Security-Review:
maintainer-attested`, a named `Security-Owner`, and a maintainer-applied
`security-reviewed` label). The untrusted workflow does not query or prove
private advisory contents; keep the advisory and exploit details out of band.

## Agent and CI boundaries

Agents use least privilege and must not deploy, rotate production credentials,
delete data, or publish artifacts without explicit authorization. CI receives
read-only permissions by default; fork/untrusted changes do not receive secrets.
See [`.security/threat-model.md`](./.security/threat-model.md) for the checkGPT
threat model and [`docs/security.md`](./docs/security.md) for the engineering rules.
