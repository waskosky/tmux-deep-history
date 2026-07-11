# Support

Before opening an issue:

1. Run `bin/tmux-deep-history doctor` from inside the affected tmux server.
2. Run `bin/tmux-deep-history status --json` and remove private paths or command names as needed.
3. Review [docs/troubleshooting.md](docs/troubleshooting.md).
4. Confirm whether another plugin or command uses `pipe-pane`.

Bug reports should include exact reproduction steps and synthetic output whenever possible. Do not post unredacted transcripts or state archives publicly.
