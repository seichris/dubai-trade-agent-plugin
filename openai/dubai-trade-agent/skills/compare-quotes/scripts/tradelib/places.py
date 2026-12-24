"""Countries as suppliers write them, in English, Chinese and ISO codes."""

from __future__ import annotations

import re

from .money import narrow

_TABLE = """
GB|United Kingdom|英国 英國|UK;U.K.;Great Britain;Britain;England
US|United States|美国 美國|USA;U.S.;U.S.A.;United States of America
CA|Canada|加拿大|
MX|Mexico|墨西哥|
BR|Brazil|巴西|
AR|Argentina|阿根廷|
CL|Chile|智利|
CO|Colombia|哥伦比亚|
PE|Peru|秘鲁|
AU|Australia|澳大利亚 澳洲|AUS
NZ|New Zealand|新西兰|
DE|Germany|德国 德國|Deutschland
FR|France|法国 法國|
IT|Italy|意大利|
ES|Spain|西班牙|
PT|Portugal|葡萄牙|
NL|Netherlands|荷兰 荷蘭|Holland;The Netherlands
BE|Belgium|比利时|
LU|Luxembourg|卢森堡|
AT|Austria|奥地利|
CH|Switzerland|瑞士|
IE|Ireland|爱尔兰|Republic of Ireland
DK|Denmark|丹麦|
SE|Sweden|瑞典|
NO|Norway|挪威|
FI|Finland|芬兰|
IS|Iceland|冰岛|
PL|Poland|波兰|
CZ|Czechia|捷克|Czech Republic
SK|Slovakia|斯洛伐克|
SI|Slovenia|斯洛文尼亚|
HU|Hungary|匈牙利|
RO|Romania|罗马尼亚|
BG|Bulgaria|保加利亚|
HR|Croatia|克罗地亚|
GR|Greece|希腊|
EE|Estonia|爱沙尼亚|
LV|Latvia|拉脱维亚|
LT|Lithuania|立陶宛|
CY|Cyprus|塞浦路斯|
MT|Malta|马耳他|
UA|Ukraine|乌克兰|
TR|Turkey|土耳其|Türkiye;Turkiye
RU|Russia|俄罗斯|
AE|United Arab Emirates|阿联酋 迪拜|UAE;U.A.E.;Dubai
SA|Saudi Arabia|沙特 沙特阿拉伯|KSA
QA|Qatar|卡塔尔|
KW|Kuwait|科威特|
BH|Bahrain|巴林|
OM|Oman|阿曼|
IL|Israel|以色列|
EG|Egypt|埃及|
ZA|South Africa|南非|
NG|Nigeria|尼日利亚|
KE|Kenya|肯尼亚|
IN|India|印度|
PK|Pakistan|巴基斯坦|
BD|Bangladesh|孟加拉|
JP|Japan|日本|
KR|South Korea|韩国 韓國|Korea;Republic of Korea
SG|Singapore|新加坡|
MY|Malaysia|马来西亚|
TH|Thailand|泰国 泰國|
VN|Vietnam|越南|Viet Nam
PH|Philippines|菲律宾|The Philippines
ID|Indonesia|印尼 印度尼西亚|
HK|Hong Kong|香港|
TW|Taiwan|台湾 臺灣|
CN|China|中国 中國|Mainland China
"""
NAMES, _ALIASES = {}, {}
for _row in _TABLE.strip().splitlines():
    _code, _name, _chinese, _english = _row.split("|")
    NAMES[_code] = _name
    for _alias in [_name] + _chinese.split() + [e for e in _english.split(";") if e]:
        _ALIASES[_alias.casefold()] = _code

# Codes that are also everyday words count only when they stand alone in a cell.
_WORDLIKE = {"NO", "IN", "AT", "IS", "BE", "IT", "ID", "CO", "SO", "MY", "PE", "SI", "SA", "CA", "PH", "CH", "ES", "AR", "MT", "OM", "PL", "CL"}
_LONG = sorted(_ALIASES, key=len, reverse=True)
_PATTERN = re.compile(r"(?<![A-Za-z])(?:%s)(?![A-Za-z$])" % "|".join(re.escape(a) for a in _LONG), re.I)
_CODE = re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9$])" % "|".join(sorted(set(NAMES) - _WORDLIKE)))
_ANY_CODE = re.compile(r"(?<![A-Za-z])(?:%s)(?![A-Za-z$])" % "|".join(NAMES))
_NOT_THAT = re.compile(r"(?i)\b(?:south|north|latin|central) america|northern ireland|印度尼西亚|new south wales")
_EXCEPT = re.compile(r"(?i)除|不含|不包括|\bexcept\b|\bexcluding\b|\bexcl\b|\bnot\b|\bother than\b")
REGION = re.compile(r"(?i)欧洲|欧盟|东南亚|中东|北美|南美|非洲|亚洲|全球|\bEU\b|\bEurope\w*|\bworldwide\b|\bzones?\s*\w+|[一二三四五六七八九\d]\s*区|分区|\bnordics?\b|\bmiddle east\b|\basia\b|\bafrica\b|\brest of\b")


EU = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())


def place_spans(text, cell=False):
    """(code, start, end) for every country named, in reading order. cell=True also accepts bare codes such as 'IT'."""
    text = narrow(str(text or ""))
    skip = [(m.start(), m.end()) for m in _NOT_THAT.finditer(text)]
    found = [(_ALIASES[m.group(0).casefold()], m.start(), m.end()) for m in _PATTERN.finditer(text) if not any(a <= m.start() and m.end() <= b for a, b in skip)]
    found += [("ID", m.start(), m.end()) for m in re.finditer("印度尼西亚", text)]
    found += [(m.group(0), m.start(), m.end()) for m in _CODE.finditer(text)]
    if cell and re.fullmatch(r"\s*[A-Z]{2}(?:\s*[/,、;&+ ]\s*[A-Z]{2})*\s*", text):
        found += [(m.group(0), m.start(), m.end()) for m in _ANY_CODE.finditer(text)]
    return sorted(set(found), key=lambda f: f[1])


def find_places(text, cell=False):
    """ISO codes of the countries a text names, each once."""
    return list(dict.fromkeys(code for code, _, _ in place_spans(text, cell)))


def excepts(text):
    return bool(_EXCEPT.search(narrow(str(text or ""))))


def country(value):
    """Turn 'UK', 'Germany' or '德国' into its ISO code."""
    text = str(value or "").strip()
    if text.upper() in NAMES:
        return text.upper()
    return _ALIASES.get(narrow(text).casefold())
