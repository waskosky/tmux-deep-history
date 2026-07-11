"""Incremental ANSI/control-sequence to searchable-text normalizer."""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field

_CSI_PARAM_RE = re.compile(r"[?<>!]?([0-9;:]*)")


@dataclass(slots=True)
class TranscriptNormalizer:
    """Turn a terminal byte stream into a useful line-oriented transcript.

    This is deliberately smaller than a terminal emulator. It strips escape
    sequences, resolves carriage-return progress updates, applies common
    horizontal cursor and erase operations, and preserves ordinary UTF-8 text.
    """

    tab_width: int = 8
    max_line_length: int = 1024 * 1024
    _decoder: codecs.IncrementalDecoder = field(init=False, repr=False)
    _state: str = field(default="normal", init=False, repr=False)
    _return_state: str = field(default="normal", init=False, repr=False)
    _sequence: list[str] = field(default_factory=list, init=False, repr=False)
    _line: list[str] = field(default_factory=list, init=False, repr=False)
    _cursor: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def feed(self, data: bytes) -> bytes:
        output: list[str] = []
        for character in self._decoder.decode(data, final=False):
            self._consume(character, output)
        return "".join(output).encode("utf-8")

    def finish(self) -> bytes:
        output: list[str] = []
        for character in self._decoder.decode(b"", final=True):
            self._consume(character, output)
        if self._line:
            self._emit_line(output)
        return "".join(output).encode("utf-8")

    def _consume(self, character: str, output: list[str]) -> None:
        if self._state == "normal":
            self._consume_normal(character, output)
        elif self._state == "escape":
            self._consume_escape(character)
        elif self._state == "csi":
            self._consume_csi(character)
        elif self._state in {"osc", "dcs", "pm", "apc"}:
            self._consume_string_sequence(character)
        elif self._state == "string_escape":
            self._state = "normal" if character == "\\" else self._return_state

    def _consume_normal(self, character: str, output: list[str]) -> None:
        codepoint = ord(character)
        if character == "\x1b":
            self._state = "escape"
        elif character == "\n":
            self._emit_line(output)
        elif character == "\r":
            self._cursor = 0
        elif character == "\b":
            self._cursor = max(0, self._cursor - 1)
        elif character == "\t":
            next_stop = ((self._cursor // self.tab_width) + 1) * self.tab_width
            while self._cursor < next_stop:
                self._write_character(" ")
        elif codepoint < 0x20 or codepoint == 0x7F:
            return
        else:
            self._write_character(character)
            if len(self._line) >= self.max_line_length:
                self._emit_line(output)

    def _consume_escape(self, character: str) -> None:
        transitions = {"[": "csi", "]": "osc", "P": "dcs", "^": "pm", "_": "apc"}
        self._state = transitions.get(character, "normal")
        self._sequence.clear()

    def _consume_csi(self, character: str) -> None:
        if 0x40 <= ord(character) <= 0x7E:
            self._handle_csi("".join(self._sequence), character)
            self._sequence.clear()
            self._state = "normal"
        elif len(self._sequence) < 256:
            self._sequence.append(character)
        else:
            self._sequence.clear()
            self._state = "normal"

    def _consume_string_sequence(self, character: str) -> None:
        if character == "\x07":
            self._state = "normal"
        elif character == "\x1b":
            self._return_state = self._state
            self._state = "string_escape"

    def _handle_csi(self, parameters: str, final: str) -> None:
        match = _CSI_PARAM_RE.match(parameters)
        raw = match.group(1) if match else ""
        parts = raw.replace(":", ";").split(";") if raw else []

        def parameter(index: int, default: int = 1) -> int:
            if index >= len(parts) or parts[index] == "":
                return default
            try:
                return int(parts[index])
            except ValueError:
                return default

        if final == "C":
            self._cursor += parameter(0)
        elif final == "D":
            self._cursor = max(0, self._cursor - parameter(0))
        elif final in {"G", "`"}:
            self._cursor = max(0, parameter(0) - 1)
        elif final in {"H", "f"}:
            self._cursor = max(0, parameter(1, 1) - 1)
        elif final == "K":
            mode = parameter(0, 0)
            if mode == 0:
                del self._line[self._cursor :]
            elif mode == 1:
                stop = min(len(self._line), self._cursor + 1)
                self._line[:stop] = [" "] * stop
            elif mode == 2:
                self._line.clear()
                self._cursor = 0
        elif final == "P":
            count = parameter(0)
            del self._line[self._cursor : self._cursor + count]
        elif final == "@":
            count = parameter(0)
            self._ensure_cursor()
            self._line[self._cursor : self._cursor] = [" "] * count
        elif final == "X":
            count = parameter(0)
            self._ensure_cursor()
            end = min(len(self._line), self._cursor + count)
            self._line[self._cursor : end] = [" "] * (end - self._cursor)
        elif final == "J" and parameter(0, 0) in {2, 3}:
            self._line.clear()
            self._cursor = 0

    def _ensure_cursor(self) -> None:
        if self._cursor > len(self._line):
            self._line.extend(" " for _ in range(self._cursor - len(self._line)))

    def _write_character(self, character: str) -> None:
        self._ensure_cursor()
        if self._cursor < len(self._line):
            self._line[self._cursor] = character
        else:
            self._line.append(character)
        self._cursor += 1

    def _emit_line(self, output: list[str]) -> None:
        output.append("".join(self._line).rstrip())
        output.append("\n")
        self._line.clear()
        self._cursor = 0
