"""Reusable Python bindings for the local LFM3ngine extension."""

import ctypes as c
import os
from pathlib import Path
from threading import Lock

from .build import LIBRARY
from .grammar import json_grammar, parse_json

DEFAULT_MAX_TOKENS = 1024
MAX_TOKENS = 3072
BUILD_REQUIRED = "Select an LFM3ngine checkout or build the extension with python -m csjson.build."


class Stats(c.Structure):
    _fields_ = [
        ("tokens", c.c_int),
        ("tokens_per_second", c.c_double),
        ("first_seconds", c.c_double),
    ]


Output = c.CFUNCTYPE(None, c.c_void_p, c.c_size_t, Stats, c.c_void_p)


class Engine:
    def __init__(self, path: Path | None, threads: int = 0, *, library: Path = LIBRARY,
                 exact_logits: bool = False):
        self.path = Path(path).expanduser() if path is not None else None
        self.threads = threads
        self.exact_logits = exact_logits
        self.handle = None
        self.lock = Lock()
        library = Path(library).resolve()
        if not library.is_file():
            raise RuntimeError(BUILD_REQUIRED)
        self.lib = c.CDLL(str(library))
        if not hasattr(self.lib, "csjson_open_with_options"):
            raise RuntimeError(BUILD_REQUIRED)
        self.lib.csjson_open_with_options.argtypes = [c.c_char_p, c.c_int, c.c_bool, c.POINTER(c.c_char_p)]
        self.lib.csjson_open_with_options.restype = c.c_void_p
        self.lib.csjson_close.argtypes = [c.c_void_p]
        self.lib.csjson_close.restype = None
        self.lib.csjson_generate_with_limit.argtypes = [
            c.c_void_p, c.c_char_p, c.c_char_p, c.c_int, Output,
        ]
        self.lib.csjson_generate_with_limit.restype = c.c_char_p

    def generate_json(self, prompt: str, schema: str = "", *, max_tokens: int = DEFAULT_MAX_TOKENS):
        """Generate JSON from schema text and return its original text and native statistics."""
        if not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt:
            raise ValueError("Enter a prompt.")
        if len(prompt.encode()) > 16_384:
            raise ValueError("The prompt exceeds 16 KiB.")
        if not isinstance(schema, str) or len(schema.encode()) > 16_384:
            raise ValueError("The schema must be a string of at most 16 KiB.")
        grammar = json_grammar(schema)
        instruction = f"Respond with JSON only.\n\n{prompt}"
        if schema.strip():
            instruction += f"\n\nFollow this JSON schema:\n{schema}"
        output, stats = self.generate(instruction, grammar, max_tokens=max_tokens)
        try:
            parse_json(output)
        except (ValueError, RecursionError) as error:
            raise RuntimeError(f"The engine returned invalid JSON: {error}") from error
        return output, stats

    def generate(self, prompt, grammar, *, max_tokens=DEFAULT_MAX_TOKENS):
        if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_TOKENS:
            raise ValueError(f"max_tokens must be an integer between 1 and {MAX_TOKENS}.")
        with self.lock:
            if self.handle is None:
                if self.path is None:
                    raise RuntimeError("Set the GGUF path in LFM3ngine or start the server with --model or MINI_MODEL.")
                error = c.c_char_p()
                self.handle = self.lib.csjson_open_with_options(
                    os.fsencode(self.path), self.threads, self.exact_logits, c.byref(error),
                )
                if self.handle is None:
                    raise RuntimeError(error.value.decode())

            chunks = bytearray()
            stats = Stats()

            @Output
            def receive(piece, length, token_stats, _data):
                nonlocal stats
                chunks.extend(c.string_at(piece, length))
                stats = token_stats

            error = self.lib.csjson_generate_with_limit(
                self.handle, prompt.encode(), grammar.encode(), max_tokens, receive,
            )
            if error is not None:
                raise RuntimeError(error.decode())
            return chunks.decode(), stats

    def close(self):
        with self.lock:
            if self.handle is not None:
                self.lib.csjson_close(self.handle)
                self.handle = None
