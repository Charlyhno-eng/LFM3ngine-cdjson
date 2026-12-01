#include "llama-grammar.h"

#include <algorithm>
#include <memory>

extern "C" int csjson_grammar_accepts(const char * source, const uint32_t * text, size_t count) {
    std::unique_ptr<llama_grammar, decltype(&llama_grammar_free_impl)> grammar(
        llama_grammar_init_impl(nullptr, source, "root", false, nullptr, 0, nullptr, 0),
        llama_grammar_free_impl);
    if (!grammar) {
        return -1;
    }

    for (size_t i = 0; i < count; ++i) {
        llama_grammar_accept(grammar.get(), text[i]);
        if (grammar->stacks.empty()) {
            return 0;
        }
    }

    return std::any_of(grammar->stacks.begin(), grammar->stacks.end(),
                       [](const llama_grammar_stack & stack) { return stack.empty(); });
}
