# Security Policy

## Supported versions

Security fixes are applied to the latest release and the default branch.

| Version | Supported |
|---|---|
| 0.1.x | Yes |
| Earlier | No |

## Reporting a vulnerability

Use GitHub's private vulnerability reporting feature or open a private security advisory in the repository. Do not include exploit details, terminal transcripts, credentials, or private filesystem paths in a public issue.

A useful report contains:

- The affected version and commit.
- tmux, Python, and operating-system versions.
- Reproduction steps using synthetic data.
- Security impact and the expected trust boundary.
- A proposed fix, when available.

## Security boundaries

The plugin executes as the user running the tmux server and can read pane output. Its state directory therefore contains data with the same confidentiality level as the terminal session. The plugin is not a sandbox, encryption system, credential scrubber, or multi-user authorization layer.

State directories are created with mode `0700`, and transcript/metadata files use mode `0600`. Users remain responsible for account security, backups, filesystem encryption, retention, and access by privileged processes.
