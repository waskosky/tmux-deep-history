# Security and privacy

## Treat transcripts as sensitive

Pane output can contain credentials, access tokens, personally identifiable information, source code, production logs, database rows, internal hostnames, and commands. Both normalized and raw streams should be classified at least as sensitively as the terminal session itself.

## Protections provided

- State directories are created or corrected to mode `0700`.
- Transcript, metadata, ready, event, and watchdog files use mode `0600`.
- Combined popup/search files are private temporary files and are removed after use.
- `LESSHISTFILE=-` prevents persistent pager search history.
- `LESSSECURE=1` limits dangerous features in `less` when it is the configured pager.
- Foreign pane pipes are not replaced by default.
- Deletion routines verify that targets remain beneath the configured state root.

## Protections not provided

- Encryption at rest.
- Secret detection or redaction.
- Isolation from the account owner, root, backup agents, endpoint security tools, or filesystem administrators.
- Integrity protection against an attacker who can modify the user's files.
- Reliable application auditing. Terminal rendering is not equivalent to structured application logs.

## Recommendations

- Keep the state directory on an encrypted local filesystem.
- Use short retention for production or customer-facing shells.
- Exclude transcript state from broad cloud synchronization and source-control tools.
- Never attach an unreviewed state directory to a public issue.
- Use application-native logs for compliance, financial, security, or legal records.
- Monitor free disk independently; retention cannot delete active runs.
- Leave automatic pipe takeover disabled.
