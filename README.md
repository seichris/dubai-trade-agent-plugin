# Dubai Trade Agent

A free prototype from WEB3 LLC for hardware founders building in China, testing in Dubai and selling internationally. Check figures against the wording of a quote. Separate complete offers from missing charges, draft follow-ups and update the decision after a new reply.

[Interactive example](https://seichris.github.io/dubai-trade-agent-plugin/) · [Downloads](https://github.com/seichris/dubai-trade-agent-plugin/releases/latest) · [Privacy](https://seichris.github.io/dubai-trade-agent-plugin/privacy.html) · [Terms](https://seichris.github.io/dubai-trade-agent-plugin/terms.html)

## Install

Choose one method. Use Python 3.9 or later and a writable folder. No provider account, additional Python libraries or API keys are needed for the offline example. AI features require a compatible host with permission to execute Python.

**Claude Code** — In the Claude Code prompt, add the marketplace and install the plugin.

```text
/plugin marketplace add seichris/dubai-trade-agent-plugin
/plugin install dubai-trade-agent@web3-hardware
```

**Codex CLI** — Use a current version of Codex.

```sh
codex plugin marketplace add seichris/dubai-trade-agent-plugin
codex plugin add dubai-trade-agent@web3-hardware
```

**ZIP** — Where your workspace supports custom plugin uploads, choose the Claude ZIP for Claude or the OpenAI ZIP for a compatible OpenAI host. These are direct downloads. Directory availability depends on platform review and workspace settings.

Start a new session and ask “Run the Dubai Trade Agent guided demo.” Try “Use the fictional box offers to compare 100 and 500 units.” Use a fresh folder for examples.

## Offline demonstration

From a checkout of this repository, run the prepared synthetic case without an AI account.

```sh
work=$(mktemp -d)
skill=plugins/dubai-trade-agent/skills/try-demo
python3 "$skill/scripts/trade.py" demo --workspace "$work" --assets "$skill/assets" --step all
```

The check returns `passed: true`. A USD 320 transfer completes a USD 2,100 offer. A repeated reply adds nothing. A correction reopens the decision. The prepared readings exercise calculations and history. For a live reading, provide the original fictional quotes in the demo assets to the compare-quotes skill.

## Working with your own offers

Use a separate private folder for each business. Keep source documents and generated reports private. Your host may process them remotely. The bundled engine runs without network requests. It writes to `trade-agent-data` under the selected folder. It cannot send, pay or book.

The rate book saves terms you confirm, with a source excerpt and dates. It compares current revisions with the exact same scope and currency, including setup fees, minimum bills and quantity limits. The underlying data is yours. No shared supplier directory is included. Check the original document before acting.

Each skill includes its own Python copy so it can also run on hosts that expose one skill at a time. See the [skill guide](plugins/dubai-trade-agent/README.md) for examples. Report problems with fictional data only in [GitHub Issues](https://github.com/seichris/dubai-trade-agent-plugin/issues).

Independent software. No affiliation with Dubai Trade, Dubai Customs or Dubai Chambers.
