# Prompt templates

Prompts live here, outside the code, and are **versioned by folder**. Never
edit a version that has been used for analyses: copy it to a new folder
(`v2/`, …), change the copy, and point `SPINEDGE_LLM_PROMPT_VERSION` at it.
Cached analyses are keyed by prompt version, so old and new results never mix,
and the backtest can compare versions fairly.

```
prompts/
└── analyst/
    └── v1/
        ├── system.md   # role, rules, output guidance (no per-match data)
        └── user.md     # per-match message; {context_json} is replaced with the input
```

The system prompt contains no per-match data, so it stays byte-identical
between requests and can be served from the prompt cache.

## Changelog

| version | date | change |
|---|---|---|
| `analyst/v1` | 2026-11-24 | first version |
