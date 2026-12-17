# Prompt templates

Prompts live here, outside the code, and are **versioned by folder**. Never
edit a version that has been used for analyses: copy it to a new folder
(`v2/`, …), change the copy, and point `SPINEDGE_LLM_PROMPT_VERSION` at it.
Cached analyses are keyed by prompt version, so old and new results never mix,
and the backtest can compare versions fairly.

```
prompts/
└── analyst/
    ├── v1/             # market analyst (uses bookmaker odds)
    │   ├── system.md   # role, rules, output guidance (no per-match data)
    │   └── user.md     # per-match message; {context_json} is replaced with the input
    ├── v2/             # fan match preview (no odds, no betting language)
        ├── system.md
        ├── user.md
    │   └── meta.json   # {"uses_odds": false}: odds are left out of the input entirely
    ├── v3/             # bettor analysis (odds, recent matches, web research)
    └── v4/             # v3 for WTT men's singles (ranking-aware research)
        ├── system.md
        ├── user.md
        ├── research.md # instructions for the Google Search research step
        └── meta.json   # {"uses_odds": true, "uses_history": true, "uses_web": true}
```

`meta.json` is optional. Without it a version receives the odds (`uses_odds: true`).

The system prompt contains no per-match data, so it stays byte-identical
between requests and can be served from the prompt cache.

## Changelog

| version | date | change |
|---|---|---|
| `analyst/v1` | 2026-11-24 | first version |
| `analyst/v3` | 2026-11-26 | bettor analysis: odds and line movement, each player's last 10 matches and the head-to-head list, and web research (Google Search, upcoming matches only) with sources; `research.md` holds the research instructions |
| `analyst/v4` | 2026-12-17 | v3 for WTT men's singles: the tour and its tiers in the system prompt, thin-market cautions for Feeder events and qualifying, and research that looks for world ranking, recent WTT results and doubles at the same event |
| `analyst/v2` | 2026-11-24 | fan preview: no odds in the input, no betting language; `market_view` = how they match up, `model_vs_market` = why SpinEdge leans this way, never an adjustment |
