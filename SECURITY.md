# Security

X_Cue is a Cue-derived single-user local media automation service designed for self-hosted personal devices and home NAS systems, not a public multi-tenant search website. The local edition opens without a login gate on trusted local networks.

- Default CLI HTTP port is bound to loopback unless explicitly configured for LAN/Docker access.
- Local write endpoints validate same-origin headers (`Origin` and `Sec-Fetch-Site`); cross-site and cross-port browser mutations are rejected.
- Do not expose a personal X_Cue instance directly to the public internet without an external authentication gateway.
- Third-party credentials (such as custom source tokens or CD2 tokens) are encrypted on disk in your local data directory; encryption is not protection against a compromised host.
- X_Cue's Xunlei adapter reads the official NAS client's short-lived `pan-auth` token from its local page at runtime. It is not written to the database, diagnostics, or logs. The official Xunlei local port must not be exposed to untrusted networks.
- X_Cue does not host, store, or distribute any audio/video media files or collect user telemetry.
- Arbitrary source URLs are an administrator capability, including LAN addresses. Do not expose this interface to untrusted users; this is not an SSRF-isolated sandbox.
- Sources may contain untrusted resource names. The UI escapes dynamic text and enforces a strict Content Security Policy.
- Credentials are redacted from API connection responses, error details, diagnostics exports, and normal logs.
- Official Docker images run as an unprivileged user (`uid=10001`) with `init` enabled, dropped Linux capabilities, and read-only root filesystem compatibility.

Back up your data directory securely. Do not share `master.key`, SQLite database files, full connection configurations, or logs containing private session state.

Report security vulnerabilities privately to the repository maintainer using GitHub private security advisories. Do not paste live credentials into public issues.
