"""Trade wording in English and Chinese. General patterns only, no company names."""

from __future__ import annotations

import re

from .money import join_abbreviations, narrow


def rx(pattern):
    return re.compile(pattern, re.I)


EXCLUDE = rx(r"不含|自行送货|客户送货|送货(?:到|至)(?:我司|我们)|\bdeliver\w* (?:the goods |your goods |goods |them |it )?to our (?:warehouse|depot|hub|facility)\b|不包(?:含|括|涵)?(?!装)|未含|未包(?:含|括)?|未税|不负责|不提供|暂不提供|无法提供|另计|另算|另付|另收|另外(?:收|计|算|付)|额外(?:收|计|付)|自理|自付|到付|除外|需自行|自送"
             r"|\bexcl\b\.?|\bexclud(?:e[sd]?|ing)\b|\bexclusive of\b|\bunpaid\b|\bdrop[- ]?off\b"
             r"|\b(?:not|never|isn't|aren't|doesn't|don't|cannot|can't)\b[^.,;，。；\n]{0,24}\b(?:includ\w*|cover\w*|provided?|offer(?:ed)?|arranged?)\b|\bwithout\b(?! (?:any )?(?:extra |additional |further )?(?:cost|charge|fee)s?\b)"
             r"|(?<!not )\b(?:charged?|quoted?|billed|invoiced|payable|paid) (?:separately|extra|additionally|on top)\b|(?<!no )(?<!any )(?<!without )\b(?:extra|additional) (?:cost|charge)s?\b|\bnot (?:for )?free\b|\bno free\b"
             r"|\bnet of\b|\bplus\b(?=\s+(?:local |import |applicable |any )?(?:vat|gst|tax|dut))|实报实销|据实|按实际?(?:产生|发生)?的?(?:费用|金额|额|数)?(?:收|结算|支付|计)|\bat (?:actual |net )?cost\b(?! price)"
             r"|\bfor (?:the )?(?:buyer|consignee|customer|receiver|importer|your)(?:'s)? (?:own )?account\b|\b(?:paid|payable|borne) by (?:the )?(?:buyer|consignee|customer|receiver|importer|you)\b")
INCLUDE = rx(r"(?<![不未])(?:包含|包括|已含|含(?![量锂电有])|全包|包(?=[税清派提送上关]))|免费|免(?=提货|取件|取货|揽收|派送|清关|挂号|操作|燃油)|\binclud(?:es?|ed|ing)\b|\bincl\b|\binclusive\b|\ball[- ]in\b|(?<!not )\bcover(?:s|ed)\b|\bfree (?=pick|collect|deliver|customs|clearance)|\bfree of charge\b|\b(?:is|are|for|comes?) (?:completely |totally |always )?free\b(?! (?:zone|time|storage|days?)\b)|(?<!duty )(?<!duty-)(?<!tax )(?<!tax-)(?<!vat )(?<!vat-)(?<!not )(?<!no )(?<!duties )\bfree(?=\s*(?:$|[.!()]|(?:for|from|over|above|if|when|in|at|with)\b))"
              r"|\b(?:no|without|without any) (?:extra |additional |further |separate )?(?:cost|charge|fee)s?\b|\bnot (?:charged|billed) (?:separately|extra|additionally)\b|\bat our (?:cost|expense)\b|\bpart of (?:the|our) (?:service|price|rate)s?\b|(?<!un)(?<!not )\bpaid\b(?! by)|\bprepaid\b")

# The named terms only. "Duties included" says something about duties, not about clearance or delivery.
DDP = rx(r"\bDDP\b|双清包税|\bdelivered,? dut(?:y|ies) paid\b")
DAP = rx(r"\bDAP\b|\bDDU\b|\bDPU\b|\bdelivered,? (?:at place|dut(?:y|ies) unpaid)\b")
TERM = rx(r"\b(DDP|DAP|DDU|DPU|EXW|FCA|FOB|CIF|CIP|CFR|CPT|FAS)\b")

TOPICS = {
    "pickup": rx(r"自行送货|客户送货|送货(?:到|至)(?:我司|我们)|\bdeliver\w* (?:the goods |your goods |goods |them |it )?to our (?:warehouse|depot|hub|facility)\b|提货|取件|取货|揽收|揽件|上门(?:收|取|提)|自送|\bpick(?:ed)?[- ]?up\b|\bcollection\b|\bcollect(?:ed)? (?:from|in|at)\b|\b(?:we|our (?:driver|truck|team)) (?:can |will |also )?collect\b(?!\s+(?:the |any |all )?(?:payment|vat|dut|tax|cod|data|fee|money))|\bdrop[- ]?off\b"),
    "customs": rx(r"(?<!出口)清关|进口报关|双清|(?<!export )\bcustoms (?:clearance|brokerage|entry)\b|\bimport clearance\b|(?<!export )(?<!security )\bclearance\b(?! sale)"),
    "duties": rx(r"关税|稅|(?<!发票)税(?!务)|(?<![a-z])(?:VAT|GST)(?![a-z])|\bdut(?:y|ies)\b|\btax(?:es)?\b|\btariffs?\b"),
    "delivery": rx(r"派送|派件|配送到|送货上门|尾程|末端|到门|送到门|\blast[- ]mile\b|\b(?:final|home|door) delivery\b|\bdoor[- ]to[- ]door\b|\bdelivery to (?:the )?(?:door|address|warehouse|consignee|recipient)\b|\bto[- ]door\b"),
    "export": rx(r"出口报关|(?<!进口)报关|\bexport (?:customs|declaration|clearance)\b"),
    "fuel": rx(r"燃油|\bfuel\b"),
    "remote": rx(r"偏远|\bremote\b"),
    "insurance": rx(r"保险|保价|\binsur\w+"),
}
SCOPE_TOPICS = ("pickup", "customs", "duties", "delivery")
TOPIC_NAMES = {"pickup": "Pickup", "customs": "Import clearance", "duties": "Duties and taxes", "delivery": "Final delivery", "export": "Export declaration",
               "fuel": "Fuel surcharge", "remote": "Remote-area surcharge", "insurance": "Insurance", "battery": "Battery acceptance", "brand": "Brand restriction",
               "value_limit": "Value limit", "weight_limit": "Weight limit", "packaging_minimum": "Packaging minimum", "minimum_order": "Minimum order", "validity": "Validity", "term": "Delivery term", "other": "Other"}

CONDITIONAL = rx(r"如果|如(?![下上图附何题期])|若|假如|一旦|除非|视(?:情况|具体|乎|产品|货|目的)|可能|超过|超出|高于|低于|(?<=\d)\s*(?:元|美元|美金|欧元|英镑|澳元|usd|eur|gbp|aud|kg|公斤|%)?\s*(?:以上|以下|以内)|取决|根据|按实际|实际产生|实报实销|预估|约(?=\s*\d)|大约|左右|待定|待确认"
                 r"|\bif\b|\bwhen\b|\bunless\b|\bover\b|\babove\b|\bexceed\w*|\bbelow\b|\bunder\b|\bsubject to\b|\bmay\b|\bmight\b|\bcould\b|\bdepend\w*|\b(?:where|as|if) applicable\b|\bestimated?\b|\bapprox\w*\b|\babout\b|\bactual\b|\bat cost\b|\bprovided\b|\btbc\b|\bto be (?:confirmed|advised)\b")
_ASK_PREFIX = rx(r"^\s*(?:Q|问|问题)\s*\d*\s*[:：.、)]")
_ASK = rx(r"吗\s*[。.!！]?$|呢\s*$|是否|能否|可否|可不可以|能不能|有没有|请问|请(?:确认|告知|提供|报|说明|帮)|多少(?:钱|天|费)?\s*$|多久\s*$"
          r"|^\W*(?:could|can|would|will|do|does|did|is|are|what|which|how|when|where)\b.{3,}\b(?:you|we|it|this|the|your|rate|price|there)\b"
          r"|\b(?:please|kindly|pls)\s+(?:confirm|advise|quote|tell|let|provide|send|state|clarify|share)\b|\b(?:let us know|we would like to know|wondering) (?:if|whether)\b")
REVISION = rx(r"更新|最新|调整后|调整为|修改|修正|更正|作废|为准|替换|改为|\brevis\w+|\bupdat\w+|\bsupersed\w+|\breplac\w+|\bcorrect(?:ed|ion)\b|\bnew (?:price|rate|quote|offer)\w*\b|\blatest\b|\bamend\w*|\binstead of\b|\bdisregard\b|旧(?:的)?(?:价|报价|表)|\bold (?:price|rate|quote|table|list)s?\b|\bno longer (?:valid|appl\w+)\b")
# Words that take an earlier price away. "Latest" and "updated" alone can also just introduce an attachment.
REPLACES = rx(r"作废|为准|替换|改为|更正|旧(?:的)?(?:价|报价|表)|\bsupersed\w+|\breplac\w+ (?:the |our |my |any |all )?(?:earlier|previous|old|last|former|prices?|rates?|quot\w+|offers?|tables?|lists?)|\binstead of\b|\bdisregard\b|\bcorrect(?:ed|ion)\b|\brevis\w+|\bamend\w*|\bold (?:price|rate|quote|table|list)s?\b|\bno longer (?:valid|appl\w+)\b")

BATTERY = rx(r"电池|帶電|带电|内置电|配套电|含电|锂|鋰|\bbatter\w+|\blithium\b|\bli[- ]?ion\b|\bUN\s?3(?:480|481|090|091)\b|\bPI\s?9(?:6[5-9]|70)\b|\bdangerous goods\b|\bDG\b")
ACCEPT = rx(r"(?:可发物品|可寄物品|可收货物)\s*[:：]|(?<!不)(?:可以?(?:接|走|发|收|运|寄)|能(?:接|走|发|收|运))|(?<!不)接受|(?<!不)支持|(?<![不无])可以(?!吗)|\baccept(?:s|ed|able)?\b|\bcan (?:be )?(?:ship|carr|tak|handl|accept|send|move)\w*|\b(?:is|are) (?:ok|okay|fine|allowed|permitted)\b|\ballowed\b|\bok\b|\byes\b|\bwe (?:ship|carry|take|handle)\b")
REFUSE = rx(r"不(?:能|可|接|收|走|发|支持|受理)|无法|拒收|禁(?:止|运|发)|暂停|仿牌勿|勿发|\bcannot\b|\bcan't\b|\bnot (?:accept\w*|allowed|permitted|possible|carried|able)\b|\b(?:do|does|will) not (?:accept|ship|carry|take|handle)\b|\bdon't (?:accept|ship|carry|take|handle)\b|\bno (?:batter\w+|brand\w*|lithium|dangerous)|\bprohibit\w*|\brefus\w+|\bunable\b|\bexcluded\b")
GENERAL_CARGO = rx(r"普货|普通货|\bgeneral (?:cargo|goods)\b|\bstandard cargo\b|\bnon[- ]battery\b|不带电")
BRAND = rx(r"品牌|仿牌|侵权|商标|授权书|\blogos?\b|\bbrand\w*|\btrade ?marks?\b|\bcounterfeit\b|\binfring\w+|\bauthori[sz]ation letter\b")
COUNTERFEIT = rx(r"仿牌|侵权|假冒|山寨|\bcounterfeits?\b|\binfring\w+|\breplicas?\b|\bfakes?\b|\bcopycats?\b")
_OWN_BRAND = rx(r"品牌|商标|授权书|\blogos?\b|\bbrand\w*|\btrade ?marks?\b|\bauthori[sz]ation letter\b")
PACKAGING = rx(r"包装|彩盒|纸盒|礼盒|外箱|\bpackag\w+|\bpacking\b|\bbox(?:es)?\b|\bcartons?\b|\bsleeves?\b|\binserts?\b")
MINIMUM = rx(r"起订|起做|起批|最少|最低|至少|起(?=[。，,;；)）\s]|$)|\bMOQ\b|\bminimum\b|\bmin\b\.?|\bat least\b|\bstarting from\b")
LIMIT = rx(r"不超(?:过)?(?:功率|容量|能量)?|不得超过|不能超过|不高于|以内|以下|低于|最高|上限|限(?:重|值|额)|≤|<|\bunder\b|\bup to\b|\bmax(?:imum)?\b\.?|\blimit\w*|\bnot exceed\w*|\bbelow\b|\bless than\b|\bno more than\b|\bcapped?\b")
VALUE = rx(r"货值|申报|价值|\bIOSS\b|\b(?:declared|goods|customs|parcel|order|shipment|consignment|invoice) value\b|\bvalue (?:of|per|under|up|below|limit|must|should)\b|\bvalued?\b")
WEIGHT_LIMIT = rx(r"限重|单件.{0,8}(?:不超过|以内|≤|<)|\bmax(?:imum)? (?:parcel |piece |package )?weight\b|\bweight limit\b|\bup to \d+(?:\.\d+)?\s?kg\b")
MIN_WEIGHT = rx(r"起重|起运(?![地港站点城仓])|最低(?:计费)?重|最低计费|最小计费|首重|不足.{0,14}按|kg\s*起|公斤起|\bmin(?:imum)?\.? (?:chargeable |billable |charged )?weight\b|\bminimum (?:charge|billing) (?:of|is)? ?\d+(?:\.\d+)? ?k?g\b|\bcharged? (?:at least|as)\b|\bminimum\b|\bmin\b")
ROUND_UP = rx(r"进位|取整|不足.{0,14}按|\bround(?:ed|ing)? up\b|\bper started\b|\beach (?:additional|started)\b|\bincrements?\b")
VOLUME = rx(r"体积重|抛重|抛货|计抛|泡重|泡货|材积|\bvolumetric\b|\bdimensional\b|\bvolume weight\b|/\s?[5-8]000\b|[÷]\s?[5-8]000\b")

BUSINESS_DAYS = rx(r"工作日|\b(?:working|business) days?\b|\bwd\b|\bbd\b")
CALENDAR_DAYS = rx(r"自然日|日历日|\bcalendar days?\b")
TRANSIT = rx(r"\bETA\b|时效|妥投|工作日|自然日|\d\s*(?:个)?\s*天|\btransit\b|\blead time\b|\b(?:working |business |calendar )?days?\b|\bdelivery time\b")
STARTS = {
    "pickup": rx(r"(?:提货|取件|揽收|取货)(?:后|之日|日)|\b(?:from|after|since|on|upon) (?:the )?(?:day of )?(?:pick[- ]?up|collection)\b|\b(?:when|once|after) we (?:have )?(?:collect|pick)\w*"),
    "receipt": rx(r"\b(?:from|after|on|upon) handover (?:at|to|in) (?:our |the )?(?:[a-z-]+ ){0,3}(?:warehouse|depot|hub)\b|(?:入仓|收货|到仓|入库|签收|收到货物?)(?:后|之日|日)|\b(?:from|after|on|upon|since) (?:the )?(?:day of |date of )?(?:our |warehouse )?(?:receipt|receiving|arrival (?:at|in) (?:our|the) (?:warehouse|depot|hub))\b|\bwarehouse receipt\b"
                  r"|\b(?:when|once|after|as soon as|(?:the )?(?:day|date|moment)(?: on which| that| when| after)?) we(?: have|'ve)? (?:receive|got|get)\w*\b|\b(?:goods|parcels?|packages?|cargo|shipments?|items?) (?:is |are |was |were |has |have )?(?:been )?(?:received|arrived?s?|checked in)\b"),
    "departure": rx(r"(?:起飞|离港|开船|航班|离境|开车)(?:后|之日|日|起)|\b(?:from|after|on|upon|since) (?:the )?(?:day of |date of )?(?:departure|ETD|take-?off|sailing|flight|uplift)\b|\b(?:flight|plane|vessel|ship|truck) (?:has )?(?:departs?|departed|leaves|left|takes off|took off|sails|sailed)\b"),
    "dispatch": rx(r"(?:仓库|仓)(?:出货|发出)(?:算|起)|(?:发货|发出|上网|出库|寄出|出货)(?:后|之日|日)|\b(?:from|after|on|upon|since) (?:the )?(?:day of |date of )?(?:dispatch|shipping|shipment|first scan)\b|\bonce (?:dispatched|shipped)\b|\bwhen we (?:dispatch|ship)\b"),
    "clearance": rx(r"清关(?:后|完成)|\b(?:from|after) (?:customs )?clearance\b"),
    "payment": rx(r"(?:付款|到账|收款)后|\b(?:from|after) (?:payment|deposit)\b"),
    "approval": rx(r"(?:确认|打样|封样|样品确认|确认样)后|\b(?:from|after) (?:sample |artwork |order |design )?(?:approval|confirmation)\b"),
}
START_NAMES = {"pickup": "after pickup", "receipt": "after the forwarder receives the goods", "departure": "after departure", "dispatch": "after dispatch",
               "clearance": "after customs clearance", "payment": "after payment", "approval": "after approval", "not_stated": "start not stated"}

# "关税预付手续费" and "duty disbursement fee" pay for a service. They are not the duty itself.
DUTY_SERVICE = rx(r"手续费|服务费|代垫|垫付|预付|\bdisbursement\b|\badvance(?:ment)?\b|\bhandling\b|\bprocessing\b|\badmin\w*|\bprepayment\b|\bservice (?:fee|charge)\b")
NOT_TRANSIT = rx(r"\bvalid|有效|\bpayment\b|付款|\bpaid within\b|\bproduction\b|\blead time\b|生产|交期|仓储|\bstorage\b|\bclaims?\b|理赔")
PIECE_PRICE = rx(r"单价|\bunit (?:price|cost)s?\b|\bprices? each\b|\bpiece prices?\b")
DAYS = rx(r"(\d+)\s*(?:(?:-|–|—|~|～|至|到|to)\s*(\d+))?\s*(?:个)?\s*(?:工作日|自然日|日历日|天|(?:(?:working|business|calendar)\s+)?days?\b)")
FREIGHT_BASE = rx(r"运费|运价|运输费|\bfreight\b|\b(?:shipping|transport|carriage|linehaul) (?:cost|charge|fee|rate|price)s?\b|\bbase rate\b|\bcarriage\b")
FIXED_BASE = rx(r"挂号费?|操作费|处理费|固定费|\bhandling\b|\bregist\w+|\bfixed (?:fee|charge)\b|\bper[- ]parcel (?:fee|charge)\b")
ALL_BASE = rx(r"总(?:运费|费用|额|价|金额)|合计|全部费用|所有费用|\btotal (?:freight|shipping|charges?|amount|cost|invoice)\b|\ball (?:charges|fees|costs)\b|\bsubtotal\b|\bsum of\b")
GOODS_BASE = rx(r"货值|申报(?:价值|货值|金额|价)|采购价|货物价值|\b(?:declared|goods|customs|merchandise|commercial|invoice|product) value\b|\bvalue of (?:the )?(?:goods|merchandise|shipment)\b|\bcost of goods\b")
DUTY_BASE = rx(r"关税|\bdut(?:y|ies)\b|\btariffs?\b")
CIF_BASE = rx(r"\bCIF\b|到岸价|完税价格")

DOCUMENT = rx(r"授权书|证明|报告|证书|\bMSDS\b|\bSDS\b|\bUN\s?38\.?3\b|\breports?\b|\bcertificat\w+|\bauthori[sz]ation\b|\bletters?\b|\bdata sheets?\b|\bdeclarations?\b")
SUPPLY_ITEMS = {
    "electronics": rx(r"电子|主板|电路板|线路板|\bPCBA?s?\b|\belectronics?\b|\bmainboard\b|\bcircuit board\b"),
    "enclosure": rx(r"外壳|壳体|塑胶|结构件|\benclosures?\b|\bhousing\b|\bcasing\b|\bshell\b"),
    "battery": BATTERY,
    "firmware": rx(r"固件|软件|\bfirmware\b|\bsoftware\b|\bflashing\b"),
    "assembly": rx(r"组装|装配|\bassembl\w+"),
    "testing": rx(r"测试|老化|质检|\btest(?:ing|s|ed)?\b|\bQC\b|\bquality (?:control|check|inspection)\b"),
    "packaging": PACKAGING,
    "branding": rx(r"丝印|镭雕|激光|贴标|定制logo|\blogos?\b|\bbranding\b|\bengrav\w+|\bprinting\b|\blabell?ing\b"),
    "certification": rx(r"认证|\bcertif\w+|\bCE\b|\bFCC\b|\bRoHS\b|\bUN\s?38\.?3\b|\bMSDS\b"),
    "tooling": rx(r"模具|开模|\btooling\b|\bmou?lds?\b"),
    "mounts": rx(r"支架|配件|\bmounts?\b|\baccessor\w+|\bbracket\w*"),
    "design": rx(r"设计|\bdesign\b|\bengineering\b|\bNRE\b"),
    "samples": rx(r"样品|打样|\bsamples?\b|\bprototypes?\b"),
}


def is_question(sentence):
    """True when wording asks for something instead of stating it."""
    text = narrow(sentence).strip().rstrip("\"'”’)） ")
    if _ASK_PREFIX.search(text):
        return True
    if text.endswith("?"):
        return True
    head, colon, tail = text.rpartition(":")
    if colon and tail.strip() and _ASK.search(head.strip()) and not _ASK.search(tail.strip()):
        return False  # "能否带电：可以" carries its own answer.
    return bool(_ASK.search(text))


_CLAUSE = re.compile(r"[，,;；。!！?？\n|/+＋]|\.(?=\s|$)|\bbut\b|但是?|\bhowever\b", re.I)


def polarity(text, topics=None):
    """Which services a sentence includes or excludes: '含清关，不含关税' -> customs in, duties out.

    A topic takes the marker before it. In "关税另计" or "pickup is not included" the marker follows.
    A list keeps the marker it opened with: "不含关税、VAT，提货费".
    """
    text, found, carried, position = join_abbreviations(narrow(text)), [], None, 0
    clauses = []
    for match in _CLAUSE.finditer(text):
        clauses.append((position, match.start()))
        position = match.end()
    clauses.append((position, len(text)))
    for start, end in clauses:
        clause = text[start:end]
        if not clause.strip():
            continue
        markers = [(m.start(), m.end(), "excluded") for m in EXCLUDE.finditer(clause)]
        markers += [(m.start(), m.end(), "included") for m in INCLUDE.finditer(clause) if not any(a < m.end() and m.start() < b for a, b, _ in markers)]
        markers.sort()
        hits = []
        for topic, pattern in (topics or TOPICS).items():
            hits += [(m.start(), topic) for m in pattern.finditer(clause)]
        leading = False
        for at, topic in sorted(hits):
            before = [m for m in markers if m[0] <= at]
            after = [m for m in markers if m[0] > at]
            marker = before[-1] if before else after[0] if after else None
            state = marker[2] if marker else carried
            if topic == "customs" and clause.startswith("双清", at) and not before:
                state = "included"  # 双清 itself means clearance at both ends.
            leading = leading or bool(before)
            if state and (topic, state) not in [(f["topic"], f["state"]) for f in found]:
                found.append({"topic": topic, "state": state, "start": start + at})
        if markers:
            carried = markers[-1][2] if leading else None
        elif not hits or len(clause.strip()) > 30:
            carried = None
    return found


_PURE = rx(r"纯电|裸电|电芯|移动电源|充电宝|\b(?:pure|loose|bare|standalone|stand-alone|spare|separate) (?:lithium )?batter\w+|\bbatter\w+ (?:alone|only|shipped alone)\b|\bpower ?banks?\b|\bUN\s?3(?:480|090)\b|\bPI\s?96[58]\b")


def refuses_only_loose_batteries(text):
    """'可接内置电池，不接纯电' refuses batteries shipped on their own. A battery inside a product is another matter."""
    refused = [c for c in _CLAUSE.split(join_abbreviations(narrow(text))) if REFUSE.search(c) and (BATTERY.search(c) or _PURE.search(c))]
    refused += [c for c in _CLAUSE.split(join_abbreviations(narrow(text))) if _PURE.search(c) and re.search(r"(?i)\bno\b|\bnot\b|不|勿|禁", c) and c not in refused]
    return bool(refused) and all(_PURE.search(c) for c in refused)


def brand_stance(text):
    """'accepted', 'refused', 'counterfeit' when only fakes are refused, or 'conditional'."""
    states = set()
    plain = re.sub(r"(?i)\b(?:no|not a) (?:problem|issue)s?\b|\bno (?:extra|additional) \w+|没问题|没有问题", " ok ", join_abbreviations(narrow(text)))
    for clause in _CLAUSE.split(plain):
        fake, own = COUNTERFEIT.search(clause), _OWN_BRAND.search(clause)
        refused = REFUSE.search(clause) or re.search(r"(?i)\bno\b|\bnot\b|不|勿|禁", clause)
        if own and refused:
            states.add("refused")
        elif own and ACCEPT.search(clause) and not CONDITIONAL.search(clause) and not DOCUMENT.search(clause):
            states.add("accepted")
        elif own:
            states.add("conditional")
        elif fake and refused:
            states.add("counterfeit")
    if "refused" in states and re.search(r"(?i)除非|\bunless\b|\bwithout\b|\bif\b", plain):
        return "conditional"
    return next((s for s in ("refused", "conditional", "accepted", "counterfeit") if s in states), "conditional")


_COUNT = r"(?P<%s>\d[\d,]*(?:\.\d+)?)\s*(?P<%s>parcels?\b|packages?\b|pcs\b|pieces?\b|orders?\b|kgs?(?![a-z])|公斤|千克|件|个|票|单)"
_FLOOR = re.compile(r"(?i)(?P<lead>\b(?:from|starting (?:from|at)|at least|over|above|more than|exceeding|min(?:imum)?\.?(?: of)?|(?:shipments|orders|consignments) of)\s+|满|达到?|≥|>=|超过|大于|>)\s*" + _COUNT % ("a", "au") + r"\s*(?P<tail>起|及?以上|or more|and (?:over|above|up))?|" + _COUNT % ("b", "bu") + r"\s*(?P<end>起|及?以上|\+|or more|and (?:over|above|up)|upwards)")
_FLOOR_BEFORE = re.compile(r"(?i)满|达到?|以上|≥|\bif\b|\b(?:shipments?|orders?|consignments?)\b")


def floor_in(sentence, topic):
    """The quantity a free service starts at: 'free pickup from 50 parcels', '满100kg免费提货'. Returns (dict or None, sentence without it)."""
    text = join_abbreviations(narrow(sentence))
    clauses = [(m.start(), m.end()) for m in re.finditer(r"(?:[^，,;；。!！?？\n(（.]|\.(?!\s|$)|(?<=\d),(?=\d))+", text)]
    for index, (start, end) in enumerate(clauses):
        if not TOPICS[topic].search(text[start:end]):
            continue
        spots = [(start, end, lambda m, c: True)]
        if index:
            spots.append((*clauses[index - 1], lambda m, c: bool(_FLOOR_BEFORE.search(c))))
        if index + 1 < len(clauses):
            spots.append((*clauses[index + 1], lambda m, c: m.start() <= 2))
        for first, last, fits in spots:
            clause = text[first:last]
            match = _FLOOR.search(clause)
            if match and fits(match, clause) and not (MIN_WEIGHT.search(clause) and re.search(r"(?i)chargeable|billable|charged|计费|起重|首重", clause)):
                number, unit = (match.group("a") or match.group("b")).replace(",", ""), (match.group("au") or match.group("bu")).lower()
                open_edge = bool(re.search(r"(?i)over|above|more than|exceeding|超过|大于|>$|以上", (match.group("lead") or "") + (match.group("tail") or "") + (match.group("end") or "")))
                return {"value": number, "unit": "kg" if unit[0] == "k" or unit in ("公斤", "千克") else "parcels", "open_edge": open_edge, "text": match.group(0).strip()}, text[:first + match.start()] + " " + text[first + match.end():]
    return None, text


def day_type(text):
    return "business" if BUSINESS_DAYS.search(text) else "calendar" if CALENDAR_DAYS.search(text) else "not_stated"


def start_of(text):
    return next((name for name, pattern in STARTS.items() if pattern.search(text)), "not_stated")


def squash(text):
    """A label without spaces, case or punctuation, so 'UK Air-Line' equals 'uk air line'."""
    return re.sub(r"[\W_]+", "", narrow(str(text or "")).casefold())
