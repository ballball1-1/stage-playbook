# Notices & Acknowledgements

Stage Playbook (`sp`) is an independent, self-contained, zero-dependency Skill pack and Python CLI licensed under the [MIT License](LICENSE). Its workflow architecture and engineering principles draw inspiration from the following open-source projects and authors:

- **pstack** by **Lauren Tan** (and the `pstack-claude` distribution maintained by Michael Denyer) — engineering principles (prove it works, subtract before you add, error-prevention inverted pyramid, verification-first drivers, `no-prose` discipline, plain-language reporting, and clean PR discipline).
- **Matt Pocock** (`mattpocock/skills`) — requirement grilling, context hard-cut spec & vertical-slice ticket contracts (`to-spec` / `to-tickets`), seam-oriented red-green TDD, sanitized pointer handoffs, dual-axis Spec + Standards review, environment retrospectives, and hotspot architecture deepening.
- **Addy Osmani** (`addyosmani/agent-skills`) — pragmatic on-demand domain checklists for API/interface contracts, security hardening, performance verification, frontend UI quality, and launch/migration safety.
- **100x-engineer-skill** by **DeadInternetStudios** — ergonomic zero-friction distribution model: single global short-prefix CLI, self-contained symlinked skill pack with multi-host `--also` auto-detection, and `skills.sh` compatibility.

All skills and code in this repository are authored as original, self-contained assets with zero runtime cloning or vendoring of third-party repositories.
