# Security and deployment scope

This is experimental local software, not a hardened production control plane. The dashboard can terminate and restart its two owned app processes and includes an authenticated intentional-crash test endpoint.

Keep it bound to loopback. Do not publish it through a tunnel, expose it on a public interface, or store production data or credentials in the demo. A per-session action token and Host/Origin checks reduce unwanted browser-origin actions; they are not a substitute for production identity, authorization, TLS and audit design. Other local applications and the machine's administrators remain inside the trust boundary.

When reporting a problem, include versions and a sanitized reproduction. Do not put credentials, private data or exploitable production details in a public issue. If the eventual GitHub repository enables private vulnerability reporting, use it. Until a private reporting channel is established, do not post sensitive material publicly.

There is no published security support window or production SLA for this prototype. Review changes to process control, database transactions, request replay and network exposure carefully.
