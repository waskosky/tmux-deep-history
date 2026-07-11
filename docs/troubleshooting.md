# Troubleshooting

## Run the built-in checks

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history doctor
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history status
```

## `pane already has a pipe`

tmux allows one output pipe per pane. Logging plugins, custom `pipe-pane` commands, terminal recorders, and automation may already own it. The plugin refuses to replace an unknown pipe.

Inspect the pane:

```bash
tmux display-message -p -t '%1' 'pane=#{pane_id} pipe=#{pane_pipe} owner=#{@deep-history-owned}'
```

Replace `%1` with the target pane identifier. Stop the other pipe or intentionally enable takeover:

```tmux
set -g @deep-history-allow-pipe-takeover 'on'
```

Takeover closes the existing consumer and may disrupt another plugin.

## New panes are not recorded

Confirm automatic startup and reload the plugin:

```bash
tmux show-options -gqv '@deep-history-auto-start'
tmux source-file "$HOME/.tmux.conf"
```

Check that named hooks exist:

```bash
tmux show-hooks -g | grep 'deep-history'
```

Then run:

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history start-all
```

## History limit changed but existing panes did not

The tmux `history-limit` is used when a pane is created. Existing panes keep their original allocation behavior. Reload the configuration, then create a new pane or window.

## Memory remains high after clearing history

First verify actual pane history bytes and the tmux server's resident set size:

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history status
```

A process memory allocator may keep freed memory mapped for reuse. This is different from live history still referenced by tmux. Closing large panes, upgrading tmux, or using a tmux build configured with an allocator that returns memory more aggressively can change observed resident memory.

## Normalized text looks odd

Full-screen applications frequently redraw cells instead of emitting newline-oriented logs. Search the raw transcript or export it:

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history export -t '%1' --mode raw
```

The normalized text is a searchable approximation; the `.ansi` stream is authoritative.

## Older output is missing

The plugin cannot recover output that tmux discarded before recording began. Confirm `@deep-history-capture-existing` is on and that auto-start occurs early in the tmux configuration.

A small startup race exists between bootstrap capture and opening the output pipe. For commands where every byte is legally or operationally critical, log the application directly in addition to using this plugin.

## Disk use is too high

Inspect and prune:

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history status
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history prune
```

Lower one or more retention limits, then reload the configuration. Active runs are never removed by pruning.

## Search does not open an interactive selector

Install `fzf`, ensure `@deep-history-use-fzf` is `on`, and launch search from an attached tmux popup. Without `fzf`, the plugin writes all matches to a temporary report and opens the pager.

## Page Up behaves unexpectedly

`@deep-history-seamless-pageup on` deliberately replaces the Page Up binding in both copy-mode tables. Set it to `off` and reload the plugin to restore normal page-up behavior while retaining the dedicated copy-mode key.

## State permission warning

The plugin attempts to enforce mode `0700` on directories and `0600` on files. Filesystems with unusual access-control behavior may not honor Unix modes. Move `@deep-history-path` to a private local filesystem and verify effective access controls.
