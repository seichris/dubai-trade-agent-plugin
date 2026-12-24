# JeebLana

Formerly Dubai Trade Agent. The plugin identifier stays `dubai-trade-agent` so existing installations and workspaces continue to work. Use [Ask JeebLana](https://dubai-trade-agent.wimyz8pp.workers.dev/ask) for dated public prices. No supplier is contacted by a rate lookup.

JeebLana by WEB3 LLC helps hardware founders manage a shipment, from choosing suppliers to deciding between freight offers. It reads the quotes you give it and shows which offers cover the whole journey, what each one costs and what still needs an answer.

## What you can ask

| Ask Claude to | Skill |
| --- | --- |
| Start a shipment for 500 bike computers from Shenzhen to Rotterdam via Dubai | `start-shipment` |
| Submit a sourcing request to WEB3 LLC after preview and consent, or check a saved request | `request-quotes` |
| Source custom boxes from Taobao and AliExpress and prepare bilingual requests | `source-suppliers` |
| Check these three factories against our criteria | `shortlist-partners` |
| Draft a separate quote request for each forwarder | `prepare-enquiries` |
| Compare these quotes | `compare-quotes` |
| Compare these rate sheets for 300 g and 500 g parcels to the UK, Germany and Australia | `compare-quotes` |
| Forwarder B replied, please update the comparison | `apply-reply` |
| Help me decide, and tell me what is still open | `decide-shipment` |
| Save confirmed courier, warehouse or box prices for another order | `rate-book` |
| Show me the demo | `try-demo` |

## How it keeps figures reliable

Claude reads each document and notes its terms. A bundled Python program checks that every figure appears in the wording quoted as its source, then calculates the totals. A fee without a price stays unknown. "Standard cargo" does not count as battery acceptance. A repeated reply changes nothing, and a changed price reopens an earlier decision.

## Comparing rate sheets and emails

Paste the emails or add the files. Text, email, HTML, CSV and XLSX files are read directly, in English or Chinese. One run covers all providers, countries and parcel weights. The report shows:

- the price per parcel for every matching service, with the minimum weight, fixed fees and proven percentages
- the line or cell behind each figure, and every place where an email and a spreadsheet disagree
- why an offer is not ranked, such as excluded duties, a missing pickup fee, a surcharge without a base or an unconfirmed battery
- questions for each provider, without the other providers' terms

Quotes from manufacturers are shown separately with their price ranges and the parts they cover. A total for one lot is never used for another quantity.

## Reusing prices

The rate book compares your own confirmed terms in a single workspace. Confirm the excerpt, dates, scope and amounts yourself. It accepts a unit price, setup fee and minimum bill. Only the latest revision is used. It has no live market feed.

## Your data

Project files stay in a `trade-agent-data` folder inside the folder you work in. That folder tells Git to ignore it. All comparison tools run locally. The optional request-quotes skill submits your approved brief to WEB3 LLC via HTTPS, and retrieves results. Save the private receipt locally and never share it. The team may share specifications with relevant suppliers. Requests expire in 90 days. See [privacy](https://dubai-trade-agent.wimyz8pp.workers.dev/privacy). Claude reads the documents you share as part of your conversation, so your Claude plan's normal data terms apply. In Cowork, a task may run in Anthropic's cloud and work on copies of the files it needs.

The comparison report contains every partner's terms. Keep it to yourself. Drafts are checked so that one partner does not see another partner's information.

## What it does not do

The program cannot message sellers directly, book, pay or check customs rules. The source-suppliers skill prepares requests and tracks replies locally. Sending requires your explicit approval and a separate marketplace-authorized buyer tool in your host. Without one you send manually. It needs Python 3.9 or later where Claude runs commands. PDFs, images and old XLS files have to be copied to text first, which Claude does. In a shipment project the report marks such figures as copied.
