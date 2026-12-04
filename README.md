# Constrained decoding module

A local playground and reusable Python module for generating JSON with LFM3ngine. Use a prompt alone for free-form JSON, or add a JSON Schema to constrain the output.

## Run the playground

On Linux, install `uv`, CMake 3.22 or later, and a C/C++ compiler. Use an LFM3ngine checkout that exports `mini_engine_api_v4`. The native API was introduced in commit `d996790`.

```sh
uv run python -m cdjson.server
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). Enter the folder that contains LFM3ngine's `CMakeLists.txt` in **LFM3ngine checkout**, then click **Use checkout**. The first compilation can take a few minutes. The app builds the standard `LFM3ngine-engine.so` from staged sources and remembers the chosen path in the Git-ignored file `.build/engine-source`. To switch checkouts, rebuild after editing the engine, or upgrade from the previous patched build, apply the path again.

The server uses the GGUF model configured in LFM3ngine. Set `MINI_MODEL` or pass `--model /path/to/lfm3-model.gguf` to select a different GGUF. The source checkout and the GGUF are configured independently.

To build from the terminal, run `uv run python -m cdjson.build /path/to/LFM3ngine`. Omitting the path uses `LFM3NGINE_SOURCE` or the sibling checkout at `../LFM3ngine`.

## Reuse the decoder

Copy the `cdjson/` directory into your Python project. It needs Python 3.10 or later and works independently of the web interface. Build the module once.

```sh
python -m cdjson.build /path/to/LFM3ngine
```

```python
from pathlib import Path
from cdjson.engine import Engine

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

If you already have a compatible `LFM3ngine-engine.so`, pass its path as `library=Path("/path/to/LFM3ngine-engine.so")` when creating the engine.

Reuse the same `Engine` instance to keep the model loaded between requests. Each generation starts a fresh context. On compatible CPUs with the LFM3 Q4_K_M model and four threads, the decoder tries the engine's fast output shortlist. It checks every chosen token against the grammar and computes exact scores for the legal rows when the shortlist has no match. Dense fallback states use the full projection. The shortlist can affect which valid output is selected. Pass `exact_logits=True` to select the highest-scoring valid token across the full vocabulary at every step.

## Examples and metrics

Choose from 20 editable examples, from a single boolean or a two-field extraction to multi-kilobyte inventory, incident log, and transit documents. The large examples use exact JSON fixtures and a higher output token limit.

The decoder supports a subset of JSON Schema. Use `required` for mandatory object keys, `minItems` and `maxItems` for array lengths (integer literals from 0 to 2,000), and `const` for exact values. Objects with a declared type only generate declared keys, in schema order. Use `additionalProperties: false` for those objects. An empty subschema `{}` allows any JSON value. Unsupported keywords and `additionalProperties: true` produce an error.

The Recipe example requires two servings, exactly four ingredients, and at least one step. The prompt asks the model to keep quantities consistent between the ingredient list and the steps.

- **TTFT** is the engine's time to first token, including prompt processing. It excludes loading the model.
- **Tokens / sec** measures decoding throughput after the first token. It is unavailable for single-token outputs.
- **Output tokens** counts the generated tokens. **Total time** measures server-side generation, including model loading on the first request.

The `POST /api/generate` endpoint accepts a `prompt`, an optional `schema` string, and an optional `max_tokens` integer from 1 to 3,072. The default limit is 1,024 tokens. Its response includes `output`, `tokens`, `seconds`, `ttft_seconds`, and `tokens_per_second`.

## Run the tests

After building the module, run `uv run --locked python -m unittest -v tests.test_grammar tests.integration`. The grammar tests use the native parser without loading a model. The HTTP integration tests use the configured LFM3 GGUF and also cover prompts that conflict with the schema.
