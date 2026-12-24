"""Input formats, printed by `trade.py format NAME` so skills and code agree."""

REQUIREMENTS = """\
Requirements file (JSON). Leave a field out or use null when the owner has not said.
{
  "title": "500 bike computers to Rotterdam",
  "product": {"description": "bike computers", "quantity": 500, "unit": "units",
              "gross_weight_kg": null, "volume_cbm": null, "packages": null, "hs_code": null},
  "battery": {"present": true, "description": "installed lithium batteries",
              "chemistry": null, "watt_hours": null, "un_number": null, "packing": null},
  "route": {"stops": [{"name": "Shenzhen factory", "short": "Shenzhen"}, "Dubai",
                      {"name": "Rotterdam warehouse", "short": "Rotterdam"}],
            "pickup": true, "delivery": true},
  "currency": "USD",
  "excluded_costs": ["duties", "taxes"],
  "ready_date": null, "deliver_by": null, "incoterm": null,
  "extra_scope": [{"id": "import-clearance", "label": "Import customs clearance", "lane": "freight"}],
  "extra_conditions": [{"id": "insurance", "label": "Cargo insurance", "lane": "freight", "covers": ["leg-1"],
                        "keywords": ["insurance", "insured"], "question": "Is the cargo insured, and to what value?"}],
  "fx": {"EUR": {"rate": "1.08", "as_of": "2027-01-10", "source": "owner's bank"}},
  "criteria": {"forwarder": [{"id": "batteries", "label": "Ships lithium batteries in equipment", "must": true}],
               "supplier": [{"id": "moq", "label": "Minimum order of 500 or less", "must": true}]},
  "private": {"budget": "2500", "notes": "never shown in drafts"},
  "evidence": {"product.quantity": "500 bike computers"}
}
Only description and two route stops are required. Describe batteries under battery, not in the product description. fx: 1 unit of the foreign currency = rate in the project currency.
pickup and delivery default to true, which means door to door. Set one to false only if the owner arranges that part separately.
evidence maps a field to the owner's exact words and needs --request FILE.
The freight scope is built from the stops: pickup, leg-1, transfer-1, leg-2, delivery. The supply scope is goods plus extras.
"""

TERMS = """\
Terms file (JSON). Every item needs "evidence": wording copied exactly from the document, one sentence or line.
{
  "charges": [
    {"id": "leg-1-freight", "label": "Shenzhen to Dubai freight", "covers": ["pickup", "leg-1"],
     "amount": "990", "currency": "USD", "evidence": "..."},
    {"id": "dubai-transfer", "label": "Dubai transfer", "covers": ["transfer-1"], "status": "unpriced", "evidence": "..."},
    {"id": "air-freight", "label": "Air freight", "covers": ["leg-1"], "rate": "4.20", "per": "kg", "currency": "USD",
     "minimum": "90", "quantity": "210", "evidence": "..."},
    {"id": "fuel", "label": "Fuel surcharge", "covers": ["leg-1"], "additional": true, "amount": "45", "currency": "USD", "evidence": "..."},
    {"id": "security", "label": "Security fee", "covers": ["leg-1"], "percent": "3", "of": ["air-freight"], "evidence": "Security fee 3% of the air freight."}
  ],
  "billed_quantities": [{"charge": "air-freight", "quantity": "210", "evidence": "We bill 210 kg."}],
  "not_covered": [{"covers": ["transfer-1", "leg-2", "delivery"], "evidence": "..."}],
  "conditions": [{"id": "battery-acceptance", "covers": ["leg-1", "leg-2"], "status": "accepted", "evidence": "..."}],
  "transit": [{"covers": ["pickup", "leg-1", "transfer-1", "leg-2", "delivery"], "days": 8, "max_days": 10, "evidence": "..."}],
  "valid_until": {"date": "2027-01-31", "evidence": "..."},
  "quoted_quantity": {"quantity": 500, "evidence": "..."},
  "stated_total": {"amount": "2420", "currency": "USD", "evidence": "..."},
  "notes": [{"id": "packing", "text": "Cartons only, no pallets", "evidence": "..."}],
  "ignored_amounts": [{"evidence": "USD 100,000", "reason": "Liability limit, not a charge"}],
  "remove": [{"term": "charge:fuel", "evidence": "..."}],
  "confirms_current_requirements": {"evidence": "..."},
  "withdrawn": {"evidence": "..."}
}
Rules
- Give a figure only if the document states it. If a fee is mentioned without a price, use status unpriced.
- If the document says nothing about a scope item, leave it out. The engine reports it as not mentioned.
- "From the factory" covers pickup, and "to the warehouse" or "door to door" covers delivery. A port or terminal does not.
- status included is for a service named as free or part of another price.
- Leave quantity out to use the shipment's own quantity, weight or volume. Give it when the document states a chargeable weight.
- If a minimum or quantity is stated in another sentence, quote it with minimum_evidence or quantity_evidence.
- If a reply only confirms the weight or quantity a rate is billed on, use billed_quantities with the existing charge id.
- In a reply, a repeated rate keeps the earlier minimum and quantity. Set either to null if the reply removes it.
- A fee for the whole shipment, such as documentation, is additional and covers the part it belongs to, for example pickup. It is counted once.
- Use outside_scope true, and no covers, for costs the project excludes, such as duties.
- Condition status is accepted, conditional, refused or unconfirmed. "Standard cargo" wording is unconfirmed.
- When the legs differ, add one condition entry for each leg with the same id.
- battery-acceptance covers legs only. Suppliers use battery-documents, which covers goods.
- For a reply, include only what the reply changes. Reuse the existing charge id to change its price. Never add a second id for it.
- When one new price replaces several charges, list the old ids under "replaces".
- confirms_current_requirements is for a partner who confirms the price after the cargo details changed. withdrawn is for an offer taken back.
- A percentage is calculated only when the document says what it applies to. List every charge id in that base under "of". Quote the base with basis_evidence if it is in another sentence.
- If the base is missing or unclear, or the fee depends on a condition, use status unpriced and ask.
- Currencies may be written as symbols, codes or names, in English or Chinese, for example 元, 美金, 欧元 or RMB/KG. 不含 means not included.
"""

PARTNER = """\
Partner file (JSON): {"id": "B", "name": "Forwarder B", "kind": "forwarder", "contact": "optional"}
kind is supplier or forwarder. Use a short id. Contact details stay in local project files.
"""

ASSESSMENT = """\
Assessment file (JSON). The evidence must be copied exactly from the document passed with --file.
{"assessments": [{"criterion": "batteries", "status": "met", "evidence": "...", "note": "optional"}]}
status is met, not_met or unclear. Leave a criterion out when the document says nothing about it.
"""

COMPARISON = """\
Comparison file (JSON) for `trade.py rates`. `trade.py read` proposes one. Correct it, set checked to true and run rates.
{
  "id": "bike-light", "title": "Bike light to four countries", "checked": true, "currency": "CNY",
  "fx": {"EUR": {"rate": "7.80", "as_of": "2027-01-06", "source": "owner's bank"}},
  "destinations": ["FR", "DE", "GB"], "owner": ["Lumen Labs"],
  "shipment": {"parcels": [{"id": "300g", "weight_kg": "0.3", "size_cm": ["18", "10", "4"]}, {"id": "500g", "weight_kg": "0.5"}], "parcels_per_shipment": null,
               "declared_value": {"amount": "40", "currency": "EUR"}, "branded": true, "documents": {"brand": false, "battery": true}, "pickup_from": "Shenzhen", "needs": ["pickup", "customs", "duties", "delivery"],
               "battery": {"present": true, "mah": "2500", "voltage": "3.7", "wh": null, "un_number": "UN3481", "packing": null}},
  "sources": [{"id": "S1", "file": "/path/quote.txt", "provider": "Northway", "buyer_lines": [[12, 14]], "vendor_lines": [15]}],
  "tables": [{"source": "S1", "sheet": "Air", "header": 3, "rows": "4-40", "service": {"column": "B"}, "goods": {"column": "C"},
              "columns": {"destination": "A", "band": "D", "minimum_weight": "G", "transit": "H"},
              "prices": [{"column": "E", "label": "Freight", "per": "kg", "currency": "CNY"}, {"column": "F", "label": "Registration", "per": "parcel", "currency": "CNY"}],
              "unit_evidence": "A2", "skip_columns": [{"column": "I", "reason": "Return fee, not needed"}]}],
  "lanes": [{"source": "S1", "service": "Blue Line", "destination": "DE", "destination_evidence": "L4", "band": null,
             "charges": [{"label": "Freight", "per": "kg", "amount": "41", "currency": "CNY", "evidence": "L7"}, {"label": "Freight for 300g", "per": "parcel", "for": "300g", "amount": "35", "evidence": "L8"}],
             "transit": {"min": 6, "max": 9, "days": "business", "from": "departure", "evidence": "L9"}, "stated_totals": [{"for": "300g", "amount": "28.30", "currency": "CNY", "evidence": "L10"}]}],
  "regions": [{"source": "S1", "name": "Zone 1", "destinations": ["DE", "FR"], "evidence": "L20"}],
  "rules": [{"source": "S1", "minimum_weight": {"kg": "0.5", "evidence": "L14"}, "round_up": {"kg": "0.1", "evidence": "L15"}, "volume_divisor": {"divisor": "6000", "evidence": "L16"},
             "transit": {"min": 4, "max": 6, "evidence": "L17"}, "transit_basis": {"from": "receipt", "evidence": "L18"}}],
  "fees": [{"source": "S1", "label": "Fuel surcharge", "percent": "12", "basis": ["freight"], "evidence": "L11", "basis_evidence": "L11"},
           {"source": "S1", "label": "Clearance", "per": "parcel", "amount": "3", "currency": "EUR", "covers": ["customs"], "evidence": "L12"},
           {"source": "S1", "label": "Import duty", "percent": "10", "basis": ["goods_value"], "covers": ["duties"], "applies": "conditional", "evidence": "L13"}],
  "statements": [{"source": "S1", "topic": "pickup", "status": "included", "evidence": "L19-20"}, {"source": "S1", "topic": "battery", "status": "accepted", "evidence": "L22"},
                 {"source": "S1", "topic": "value_limit", "max": "150", "currency": "EUR", "evidence": "L16"}],
  "revisions": [{"newer": "S3", "older": ["S1"], "evidence": "L5"}],
  "supplier_needs": {"items": ["electronics", "enclosure", "battery", "assembly"], "quantities": [500, 1000]},
  "supplier_quotes": [{"source": "S5", "product": "Bike light",
     "prices": [{"min_quantity": 500, "max_quantity": 999, "low": "11.20", "high": "12.80", "currency": "USD", "evidence": "L6"}],
     "one_off": [{"label": "Tooling", "amount": "3500", "currency": "USD", "covers": ["tooling"], "evidence": "L10"}],
     "lots": [{"label": "Manual assembly", "quantity": 200, "low": "400", "high": "500", "currency": "USD", "covers": ["assembly"], "evidence": "L12"}],
     "scope": [{"item": "battery", "status": "included", "evidence": "L8"}], "minimum_order": {"quantity": 500, "unit": "units", "evidence": "L6"},
     "packaging_minimum": {"quantity": 1000, "unit": "boxes", "evidence": "L11"}, "term": {"code": "EXW", "evidence": "L6"}, "lead_time": {"min": 25, "max": 30, "evidence": "L13"}}],
  "ignore": [{"source": "S1", "evidence": "L30", "reason": "Liability limit, not a charge"}]
}
Leave out what does not apply. Only destinations, parcels, sources and at least one price are needed.
Evidence
- Point at a line (L12, L19-20), a cell (C5 or Air!C5), or copy exact wording. Text exports that label their cells, such as "A5 France | C5 38", use the same cell names.
- In a pasted table, header and rows are line numbers and columns are A, B, C in order. Its cells have no names, so quote the line (L7, not F7). In a labelled export they are the labels.
- transit_basis takes from (pickup, receipt, departure, dispatch, clearance, payment or approval) and days (business or calendar).
- owner_confirmed: true on a pickup, customs, duties, delivery or similar statement, or on transit_basis, accepts wording the engine does not recognise. Use it only after the owner has read the exact sentence and agreed. It never overrides wording that says the opposite.
- If a text export holds several sheets, read lists each as its own table. Set sheet to the name read shows. A cell that appears twice keeps its row open. Never pick one yourself.
- A buyer's question never supports a term. Quote the question together with its answer when the answer is only "yes". If read marks lines as unclear, set vendor_lines or buyer_lines after checking who wrote them.
Prices
- per is kg, parcel or shipment. The document has to state the unit in the cell, its heading or unit_evidence.
- A price without a unit counts as the price of one parcel only when a separate weight column gives a single weight, such as 0.5 kg. Map that column as band. Add the stated minimum under rules. No price is carried to a heavier weight.
- For one price in running text, set band to "0.5 kg" on the lane, or use "for" when the wording names the parcel weight.
- A line with two weight ranges, such as "0-0.5kg 85/kg, 0.5-2kg 78/kg", needs one lane for each range, with its band and the shared parcel fee in both.
- Price columns for different weights, such as "Up to 0.3 kg | Up to 0.5 kg", each take their own band inside prices: {"column": "C", "band": "up to 0.3 kg", "per": "parcel"}.
- goods on a lane or column, such as "带电" or "普货", keeps battery rates and general cargo rates apart. A general cargo rate is not used for battery goods when the provider also gives a battery rate.
- "from EUR 25", "25元起" and "approx. EUR 5" are not final prices. The engine keeps them open and asks for the exact one.
- percent needs a basis the wording names: freight, fixed, goods_value, duty or all_charges. Leave basis out when it is unclear. The report then shows what it could mean.
- A fee the document names without an amount is {"label": "Remote area", "unpriced": true, "evidence": "L9"}.
- applies is always, conditional or optional. Conditional fees never enter a total, and the offer is not ranked while one is open.
Statements
- topic: pickup, customs, duties, delivery, export, fuel, remote, insurance (status included, excluded, conditional or not_relevant with a reason), term (DDP, DAP), battery (accepted, refused, conditional, unconfirmed),
  brand (accepted, refused, conditional), value_limit, weight_limit, packaging_minimum, minimum_order, validity (date), other (text).
- battery accepted also fits "yes, with report X". The report then lists the document for the owner. shipment.documents says which ones the owner already has.
- A battery or brand note in a row of a table, or the DDP or DAP in it, is read with the row. Extra statements are not needed.
- "Billed at cost", "实报实销", "net of VAT" and "delivered to our warehouse by you" mean excluded.
- Wording such as "free pickup from 50 parcels" or "满100kg免提货费" needs parcels_per_shipment. Without it the offer stays open. Enter the fee charged below that quantity as well.
- Refusing counterfeits (仿牌) says nothing about the owner's own brand. Leave brand open and ask.
- Refusing loose batteries (纯电) does not refuse a battery inside a product.
- Add services, destinations or goods to limit a rule, fee or statement. Exclusions in the documents count even if you leave them out.
- A revision needs wording that says it replaces earlier prices. Without it, two different prices both stay open.
- If only some prices changed, add destinations, services or goods to the revision. The wording has to name them. If a document says that older prices no longer hold and there is no revision entry, the provider's other offers stay open. List that line under ignore only after the owner has confirmed that it does not affect them.
Product quotes
- supplier_needs lists the parts and quantities the owner wants. Leave max_quantity out unless the document states an upper limit. If a quantity is not known, use the ones the supplier quotes.
- prices are per unit. one_off is a cost that does not depend on the quantity, such as tooling.
- lots is one total for a stated quantity, such as "USD 400-500 in total for 200 units". It is shown per unit for that lot only and never used for another quantity.
- Product quotes are never added to shipping. "Turnkey" counts only when every part in supplier_needs is named as included.
"""

ALL = {"requirements": REQUIREMENTS, "terms": TERMS, "partner": PARTNER, "assessment": ASSESSMENT, "comparison": COMPARISON}
