# JeebLana

Formerly Dubai Trade Agent. The plugin identifier stays `dubai-trade-agent` for compatibility. The directory edition may still show the original name. [Ask JeebLana](https://jeeblana.com/ask) for sourced public prices or prepare a custom brief. Lookups and quote requests are free during the pilot. Supplier and carrier charges are separate.

A free prototype from WEB3 LLC for hardware founders building in China, testing in Dubai and selling internationally. Check figures against the wording of a quote. Separate complete offers from missing charges, draft follow-ups and update the decision after a new reply.

[Interactive example](https://jeeblana.com/) · [Downloads](https://github.com/seichris/dubai-trade-agent-plugin/releases/latest) · [Privacy](https://jeeblana.com/privacy.html) · [Terms](https://jeeblana.com/terms.html)

## Connect ChatGPT or Claude

[Connect to JeebLana](https://jeeblana.com/connect) using the remote MCP server at `https://jeeblana.com/mcp` and OAuth. Use the same browser to authorize both apps. You can compare public rates, list your shared requests, read published replies and prepare a private draft. Review each draft on the website before submitting it. Keep private receipt links out of chat.

Existing requests stay private until you choose to share them. You can disconnect an app from the connections page. These custom connections are separate from the directory editions. Availability depends on your plan and workspace permissions.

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

Start a new session and ask “Run the JeebLana guided demo.” Try “Use the fictional box offers to compare 100 and 500 units.” Use a fresh folder for examples.

## Request quotes from the sourcing team

[Submit on the website](https://jeeblana.com/requests) or ask the direct-download Claude or Codex plugin, “Prepare a sourcing request for 500 printed mailer boxes delivered to Shenzhen. Show me the brief before submitting.” Specify dimensions, materials and timing. Review the exact details. Only approve specifications you can share with suppliers. Omit personal information, exact addresses, confidential files and account credentials.

With your approval, the optional request-quotes skill submits the brief to WEB3 LLC over HTTPS. The team handles sourcing asynchronously. We retain requests and replies for up to 90 days. Ask the plugin to check the request in the same private workspace, or open its local receipt to read updates, enable browser alerts or delete the request. Keep the receipt and key private. Anyone with the link can read and delete the request. No order is placed.

The website files in this repository mirror the public interface. The hosted inbox, operator service and private database are managed separately by WEB3 LLC. The platform directory editions have separate capabilities and release schedules.

## Draft your own enquiries offline

Ask “Help me source 100, 500 and 1,000 printed mailers for Shenzhen delivery. Prepare Taobao and AliExpress enquiries and track the replies.” Supply seller IDs, listing links and the product details you have permission to use. Check translations, dimensions and currency. The new skill supports Chinese and English requests for products, services and packaging.

The downloadable plugin includes a local inquiry ledger. It records drafts, delivery references and incoming replies while preventing duplicate claims. It has no built-in marketplace account or unattended polling. For manual delivery, send the draft yourself and provide the receipt and replies. Automatic search, delivery or collection requires an appropriately authorized tool in your host and permission for that operation. Taobao requires [prior written platform approval](https://terms.alicdn.com/legal-agreement/terms/c_platform_service_agreement/20250822113153903/20250822113153903.html) for third-party agents. AliExpress listing search alone does not grant messaging access. The directory editions are separate.

[Explore public rates](https://jeeblana.com/rates) for warehousing, packaging and shipping. These never include your private seller conversations.

## Offline demonstration

From a checkout of this repository, run the prepared synthetic case without an AI account.

```sh
work=$(mktemp -d)
skill=plugins/dubai-trade-agent/skills/try-demo
python3 "$skill/scripts/trade.py" demo --workspace "$work" --assets "$skill/assets" --step all
```

The check returns `passed: true`. A USD 320 transfer completes a USD 2,100 offer. A repeated reply adds nothing. A correction reopens the decision. The prepared readings exercise calculations and history. For a live reading, provide the original fictional quotes in the demo assets to the compare-quotes skill.

## Working with your own offers

Use a separate private folder for each business. Keep source documents and generated reports private. Your host may process them remotely. The local comparison engine runs without network requests. Online submissions and status checks are optional. It writes to `trade-agent-data` under the selected folder. It cannot send, pay or book.

The rate book saves terms you confirm, with a source excerpt and dates. It compares current revisions with the exact same scope and currency, including setup fees, minimum bills and quantity limits. The underlying data is yours. No shared supplier directory is included. Check the original document before acting.

Each skill includes its own Python copy so it can also run on hosts that expose one skill at a time. See the [skill guide](plugins/dubai-trade-agent/README.md) for examples. Report problems with fictional data only in [GitHub Issues](https://github.com/seichris/dubai-trade-agent-plugin/issues).

Independent software. No affiliation with Dubai Trade, Dubai Customs or Dubai Chambers.
