# LFM3ngine-csjson

A local playground and reusable Python module for generating JSON with LFM3ngine. Use a prompt alone for free-form JSON, or add a JSON Schema to constrain the output.

## Run the playground

On Linux, install `uv`, Git, CMake 3.22 or later, and a C/C++ compiler. Keep a local LFM3ngine source checkout. The extension was verified against LFM3ngine commit `a94b8c3`.

```sh
uv run python -m csjson.server
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). Enter the folder that contains LFM3ngine's `CMakeLists.txt` in **LFM3ngine checkout**, then click **Use checkout**. The first compilation can take a few minutes. The app builds from a staged copy and remembers the chosen path in the Git-ignored file `.build/engine-source`. To switch checkouts or rebuild after editing the engine, apply the path again.

The server uses the GGUF model configured in LFM3ngine. Set `MINI_MODEL` or pass `--model /path/to/lfm3-model.gguf` to select a different GGUF. The source checkout and the GGUF are configured independently.

To build from the terminal, run `uv run python -m csjson.build /path/to/LFM3ngine`. Omitting the path uses `LFM3NGINE_SOURCE` or the sibling checkout at `../LFM3ngine`.

## Reuse the decoder

Copy the `csjson/` directory, including `csjson/native/`, into your Python project. It needs Python 3.10 or later and works independently of the web interface. Build the extension once.

```sh
python -m csjson.build /path/to/LFM3ngine
```

```python
from pathlib import Path
from csjson.engine import Engine

engine = Engine(Path("/path/to/LFM3-1.7B-Q4_K_M.gguf"))
try:
    output, stats = engine.generate_json(
        "What city does Camille live in? Camille lives in Nantes.",
        '{"type":"object","properties":{"city":{"type":"string"}},"required":["city"]}',
    )
    print(output, stats.tokens_per_second)
finally:
    engine.close()
```

Reuse the same `Engine` instance to keep the model loaded between requests. Each generation starts a fresh context. On compatible CPUs with the LFM3 Q4_K_M model and four threads, the decoder tries the engine's fast output shortlist. It checks every chosen token against the grammar and computes exact scores for the legal rows when the shortlist has no match. Dense fallback states use the full projection. The shortlist can affect which valid output is selected. Pass `exact_logits=True` to select the highest-scoring valid token across the full vocabulary at every step.

## Examples and metrics

Choose from 20 editable examples, from a single boolean or a two-field extraction to multi-kilobyte inventory, incident log, and transit documents. The large examples use exact JSON fixtures and a higher output token limit.

- **TTFT** is the engine's time to first token, including prompt processing. It excludes loading the model.
- **Tokens / sec** measures decoding throughput after the first token. It is unavailable for single-token outputs.
- **Output tokens** counts the generated tokens. **Total time** measures server-side generation, including model loading on the first request.

The `POST /api/generate` endpoint accepts a `prompt`, an optional `schema` string, and an optional `max_tokens` integer from 1 to 3,072. The default limit is 1,024 tokens. Its response includes `output`, `tokens`, `seconds`, `ttft_seconds`, and `tokens_per_second`.
