#include "engine.h"

__attribute__((visibility("default")))
MiniEngine *csjson_open_with_options(const char *model_path, int threads, bool exact_logits,
                                    const char **error)
{
    const MiniOptions options = {
        .model_path = model_path,
        .threads = threads,
        .context = 8192,
        .max_tokens = 3072,
        .greedy = true,
        .full_logits = exact_logits,
    };
    atomic_bool cancel = false;
    return mini_open(&options, &cancel, error);
}

__attribute__((visibility("default")))
void csjson_close(MiniEngine *engine)
{
    mini_close(engine);
}

__attribute__((visibility("default")))
const char *csjson_generate_with_limit(MiniEngine *engine, const char *question, const char *grammar,
                                      int max_tokens, MiniOutput output)
{
    atomic_bool cancel = false;
    mini_reset(engine);
    const MiniResult result = mini_generate_grammar(engine, question, grammar, max_tokens,
                                                    &cancel, output, NULL);
    if (result.error) {
        return result.error;
    }
    return result.status == MINI_DONE ? NULL : "Generation reached its token limit before completing the JSON.";
}
