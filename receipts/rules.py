"""Extract deterministic offer and risk signals from the body and sender."""

import os
import re

from .models import Email, FLAGS, Receipt, RuleResult, Signal

MONEY = r"(?<![\w])(?:US\$|\$|USD\s+)\s*(?:\d{1,3}(?:,\d{3}){1,4}|\d{1,15})(?:\.\d{1,2})?(?!\d|,\d|\.\d)(?:\s*[kK]\b)?(?:\s+USD\b)?"
DATE_TEXT = r"(?:\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.(?=[ \t]*\d)|[^\n.;!?])+"
TERM_PATTERNS = {
    "deliverables": (
        r"\b(?:deliverables?|content required)\s*:\s*(?P<value>[^\n.;!?]+)"
        r"|(?<![$,\d.])\b(?P<count>(?:(?:\d+|one|two|three)\s+(?:[\w-]+[ \t]+){0,5}?"
        r"(?:videos?|posts?|stories|reels?|story frames?|photos?|streams?|mentions?|articles?)\b)"
        r"(?:\s*(?:\+|,|and)\s*(?:\d+|one|two|three)\s+(?:[\w-]+[ \t]+){0,5}?"
        r"(?:videos?|posts?|stories|reels?|story frames?|photos?|streams?|mentions?|articles?)\b)*)"
    ),
    "timeline": (
        rf"\b(?:timeline|deadline|post date)\s*:\s*(?P<value>{DATE_TEXT})"
        rf"|\b(?:post|publish|deliver|submit|go live|live|due)\s+(?:by|on|before|within)\s+{DATE_TEXT}"
        rf"|\b(?:post|publication|delivery) (?:deadline|date) (?:is |of )?{DATE_TEXT}"
    ),
    "usage_rights": (
        r"\b(?:usage(?: rights)?|whitelisting)\s*:\s*(?P<value>[^\n.;!?]+)"
        r"|\b(?:no\s+)?(?:(?:\d+\s+(?:days?|weeks?|months?|years?)\s+of\s+)?"
        r"(?:perpetual\s+)?(?:worldwide\s+)?usage rights"
        r"|(?:(?:paid|unpaid)\s+)?whitelisting|spark ads|brand reuse|repost(?:ing)?)\b[^\n.;!?]*"
    ),
    "exclusivity": (
        r"\b(?:exclusivity|non-compete)\s*:\s*(?P<value>[^\n.;!?]+)"
        r"|\b(?:no |\d+\s+(?:days?|weeks?|months?|years?)(?:\s+of)?\s+)?"
        r"(?:exclusivity|non-compete)\b[^\n.;!?]*"
        r"|\b(?:exclusive with us|(?:no|avoid|cannot work with) competing brands)\b[^\n.;!?]*"
    ),
    "payment_terms": (
        r"\bnet\s*-?\s*\d{1,3}\b"
        r"|\b(?:payment terms)\s*:\s*(?P<value>[^\n.;!?]+)"
        r"|\bpayment (?:is )?(?:upon|on|within|after)\s+[^\n.;!?]+"
    ),
}
FLAG_PATTERNS = {
    "perpetual_usage": (
        r"\b(?:perpetual|in perpetuity|forever|without an end date)\b[^\n.;!?]{0,55}"
        r"\b(?:usage|reuse|licen[cs]e|rights)\b"
        r"|\b(?:usage|reuse|licen[cs]e|rights)\b[^\n.;!?]{0,55}\b(?:in perpetuity|perpetual|forever)\b"
    ),
    "unpaid_whitelisting": (
        r"\b(?:unpaid|free)\s+whitelisting\b"
        r"|\b(?:whitelisting|spark ads)\b[^\n.;!?]{0,60}\b(?:at no (?:extra )?(?:cost|fee)|without (?:extra )?pay(?:ment)?|unpaid)\b"
    ),
    "broad_exclusivity": (
        r"\b(?:exclusivity|non-compete)\b[^\n.;!?]{0,70}\b(?:all brands|all categories|any other brands?|any brand|worldwide)\b"
        r"|\b(?:broad|blanket|industry-wide|worldwide) (?:exclusivity|non-compete)\b"
        r"|\b(?:cannot|may not)\s+work\s+with\s+(?:any|all)\s+(?:other\s+)?brands?\b"
    ),
    "slow_payment": r"\bnet\s*-?\s*(?:[6-9]\d|[1-9]\d{2})\b",
    "upfront_fee": (
        r"\b(?:up[ -]?front|processing|registration|activation|shipping|handling)\s+(?:[\w-]+\s+)?fee\b"
        r"|\b(?:you\s+(?:must|need to|will need to)\s+|please\s+|to participate,?\s+)pay\b[^\n.;!?]{0,70}"
        r"\b(?:up[ -]?front|ship(?:ping)?|fee|deposit|crypto(?:currency)?|wallet)\b"
        r"|\b(?:pay|send|transfer|deposit)\b[^\n.;!?]{0,50}\b(?:crypto(?:currency)?|wallet address)\b"
        r"|\b(?:you\s+(?:must|need to|will need to)\s+|please\s+)(?:cover|prepay)\s+(?:the\s+)?(?:shipping|handling)(?:\s+costs?)?\b"
    ),
    "off_platform_move": (
        r"\b(?:move|continue|message|contact|chat|reach)\b[^\n.;!?]{0,65}"
        r"\b(?:telegram|whatsapp|(?:encrypted|private) chat app|off[- ]platform)\b"
    ),
    "credential_request": (
        r"\bverify\s+(?:your\s+)?(?:account|identity|credentials)\b"
        r"|\b(?:enter|share|provide|submit|send|confirm)\b[^\n.;!?]{0,40}"
        r"\b(?:password|login code|security code|one[- ]time code|credentials|recovery phrase)\b"
    ),
    "urgency_pressure": (
        r"\b(?:reply|respond|act|confirm|pay)\s+(?:immediately|right now|within\s+\d+\s+(?:minutes?|hours?))\b"
        r"|\b(?:last chance|or lose your slot|offer expires (?:today|tonight)|final warning)\b"
    ),
}
PAID = r"\b(?:paid (?:opportunity|collab(?:oration)?|partnership|campaign|brief|deal)|guaranteed (?:flat )?(?:fee|payment))\b"
PRODUCT_ONLY = r"\b(?:product[- ]only|gift[- ]only|no\s+(?:cash(?: payment)?|paid budget|payment|fee|monetary compensation)|unpaid (?:collab(?:oration)?|partnership))\b"
GIFT = r"\b(?:gift(?:ing|ed)? (?:offer|package|campaign|collab(?:oration)?)|complimentary (?:kit|product|package|sample)|send you (?:a|our|some) .{0,35}(?:for free|as a gift))\b"
COLLAB = r"\b(?:collab(?:oration)?|partnership)\b"
COLLAB_OFFER = (
    r"\b(?:love|like|want|hope|invite|interested|propos(?:e|ing)|offer|explor(?:e|ing)|looking)"
    r"\b[^\n.;!?]{0,50}\b(?:collab(?:oration)?|partnership)\b"
)
AFFILIATE = r"\b(?:affiliate (?:offer|program|partnership|link)|\d+(?:\.\d+)?\s*%\s*(?:sales\s+)?commission|(?:referral|discount|affiliate) code|revenue share|commission[- ]only)\b"
SPAM = r"\b(?:newsletter|mailing list|unsubscribe|bulk outreach|mass mailing|general bulletin)\b"
SCAM_FLAGS = {"upfront_fee", "off_platform_move", "lookalike_domain", "credential_request"}
NAME_PATTERN = r"^[ \t]*(?P<label>brand|contact(?: name)?)[ \t]*:[ \t]*(?P<name>[^\n\r]+)"


def _signal(name: str, match: re.Match[str]) -> Signal:
    return Signal(name, match[0], *match.span())


def _negative_prefix(text: str, start: int) -> bool:
    leading = text[max(0, start - 55):start]
    return bool(re.search(
        r"\b(?:no|never|not|required no|without|don't|do not)\s+"
        r"(?:(?:any|a|an|the|need to|request|charge|ask for)\s+){0,3}$",
        leading, re.I,
    ))


def non_cash_or_commission(body: str, start: int, end: int) -> bool:
    quote = body[start:end]
    amount = re.search(MONEY, quote, re.I)
    if amount:
        after = body[start + amount.end():]
        return bool(re.match(
            r"[ \t]+(?:(?:in[ \t]+)?store credit\b|commission\b|"
            r"(?:per|for (?:each|every))[ \t]+(?:(?:new|completed|successful|qualified)[ \t]+)?"
            r"(?:sales?|orders?|referrals?|sign[ -]?ups?|conversions?|members?|subscribers?|purchases?|"
            r"user[ \t]+who[ \t]+signs?[ \t]+up)\b)",
            after, re.I,
        ))
    return bool(re.search(r"\d\s*%", quote) and re.search(r"\b(?:commission|sales|revenue share)\b", quote, re.I))


def _fee(body: str) -> tuple[Receipt, Signal] | None:
    for match in re.finditer(MONEY, body, re.I):
        prior = re.split(r"[;!\n?]|(?<!\d)\.(?!\d)", body[max(0, match.start() - 75):match.start()])[-1]
        after = body[match.end():match.end() + 45]
        if _negative_prefix(body, match.start()) or re.search(
            r"(?:\b(?:retail|valued|value of|worth|shipping|processing|deposit)\b"
            r"|\b(?:you|creators?)\s+(?:must |need to |will )?pay\b)[^;.!?\n]{0,25}$",
            prior, re.I,
        ) or re.match(r"\s+(?:shipping|retail|deposit|upfront fee|joining fee|in product)\b", after, re.I):
            continue
        if not (
            re.search(r"\b(?:pay|offer|fee|budget|rate|compensation|payment|paid)\b[^;.!?\n]{0,35}$", prior, re.I)
            or re.match(r"\s+(?:flat\b|per\s+(?:video|post)|(?:creator|flat) fee\b|(?:for|in exchange for)\s+(?:\d+\b|(?:a |the |your )?(?:video|post|deliverables?|content)))", after, re.I)
        ):
            continue
        quote = match[0]
        if non_cash_or_commission(body, *match.span()):
            continue
        number = re.search(r"\d[\d,]*(?:\.\d+)?", quote)[0].replace(",", "")
        value = float(number) if "." in number else int(number)
        if re.search(r"\d\s*k\b", quote, re.I):
            value *= 1000
        return {"value": value, "quote": quote, "start": match.start(), "end": match.end()}, _signal("fee", match)
    return None


def _sender_signals(email: Email, brand: str) -> list[Signal]:
    sender = re.search(r"@(?P<domain>[^\s<>@]+)", email.from_email)
    if not sender:
        return []
    domain = sender["domain"].lower().rstrip(".")
    labels = domain.split(".")
    # Removing the last label handles fictional domains and common public suffixes.
    label = labels[-2] if len(labels) > 1 else labels[0]
    quote = sender["domain"]
    start, end = sender.span("domain")
    configured = {part.strip().lower() for part in os.getenv("RECEIPTS_FREEMAIL_DOMAINS", "").split(",")}
    if domain in configured or label in {"freemail", "webmail", "publicmail"}:
        return [Signal("free_mail_sender", quote, start, end, "from_email")]
    claim = re.sub(r"[^a-z0-9]", "", brand.lower())
    label = re.sub(r"[^a-z0-9]", "", label)
    if not claim or label == claim or label in claim:
        return []
    substitutions = str.maketrans("013457", "oleast")
    if len(claim) >= 5 and label.translate(substitutions) == claim:
        return [Signal("lookalike_domain", quote, start, end, "from_email")]
    if len(claim) >= 6 and len(claim) == len(label):
        differences = [index for index, pair in enumerate(zip(claim, label)) if pair[0] != pair[1]]
        if len(differences) == 1 or (
            len(differences) == 2 and differences[1] == differences[0] + 1
            and label[differences[0]:differences[1] + 1] == claim[differences[0]:differences[1] + 1][::-1]
        ):
            return [Signal("lookalike_domain", quote, start, end, "from_email")]
    return []


def classify(email: Email) -> RuleResult:
    body = email.body
    terms: dict[str, Receipt | str] = {}
    signals = []
    fee = _fee(body)
    if fee:
        terms["fee"], fee_signal = fee
        signals.append(fee_signal)
    for term, pattern in TERM_PATTERNS.items():
        regex = re.compile(pattern, re.I)
        offset = 0
        while match := regex.search(body, offset):
            offset = match.end()
            group = next((name for name, value in match.groupdict().items() if value), 0)
            quote = match[group].strip()
            if term == "deliverables" and group == "count" and re.search(
                r"\bUSD[ \t]+$", body[:match.start(group)], re.I,
            ):
                offset = match.start(group) + 1
                continue
            start = match.start(group) + len(match[group]) - len(match[group].lstrip())
            terms[term] = {"value": quote, "quote": quote, "start": start, "end": start + len(quote)}
            signals.append(Signal(term, quote, start, start + len(quote)))
            break
    for match in re.finditer(NAME_PATTERN, body, re.I | re.M):
        key = "brand_name" if match["label"].lower() == "brand" else "contact_name"
        terms.setdefault(key, match["name"].strip())
    for flag, pattern in FLAG_PATTERNS.items():
        for match in re.finditer(pattern, body, re.I):
            prior = body[max(0, match.start() - 64):match.start()]
            if flag == "upfront_fee" and re.search(
                r"\b(?:we|our (?:team|brand))\s+(?:will |can |always |would )?(?:cover|waive|pay|handle)"
                r"\s+(?:(?:for|your|the|all|any|a)\s+)*$", prior, re.I,
            ):
                continue
            if not _negative_prefix(body, match.start()) and not (
                flag == "broad_exclusivity" and re.match(r"\s*(?:is not|does not|is waived)\b", body[match.end():], re.I)
            ):
                signals.append(_signal(flag, match))
                break
    signals.extend(_sender_signals(email, str(terms.get("brand_name") or email.from_name)))

    def mark(name: str, pattern: str, *, ignore_negated: bool = False) -> bool:
        for match in re.finditer(pattern, body, re.I):
            if not ignore_negated or not _negative_prefix(body, match.start()):
                signals.append(_signal(name, match))
                return True
        return False

    explicit_gift = mark("product_only", PRODUCT_ONLY)
    gift = mark("gift_offer", GIFT, ignore_negated=True)
    collab = mark("collab_wording", COLLAB)
    collab_offer = mark("collab_offer", COLLAB_OFFER, ignore_negated=True)
    paid = mark("paid_offer", PAID, ignore_negated=True) or fee is not None
    affiliate = mark("affiliate_offer", AFFILIATE, ignore_negated=True)
    spam = mark("bulk_mail", SPAM)
    scam_flags = SCAM_FLAGS.intersection(signal.name for signal in signals)
    if scam_flags:
        flags = [flag for flag in FLAGS if flag in {signal.name for signal in signals}]
        markers = ", ".join(flag.replace("_", " ") for flag in flags if flag in scam_flags)
        return RuleResult("scam", 0.99, f"Scam markers in message or sender: {markers}.", terms, signals, flags)

    disguised = collab and not paid and not affiliate and (
        explicit_gift or gift or "deliverables" in terms or (collab_offer and not spam)
    )
    if disguised:
        collab_signal = next(signal for signal in signals if signal.name == "collab_wording")
        signals.append(Signal("disguised_gift", collab_signal.quote, collab_signal.start, collab_signal.end))
    signal_names = {signal.name for signal in signals}
    flags = [flag for flag in FLAGS if flag in signal_names]
    if paid and explicit_gift:
        return RuleResult(None, 0.45, "The body states both a paid offer and product-only or unpaid terms.", terms, signals, flags, conflict=True)
    if paid:
        return RuleResult("paid_deal", 0.91, "The body offers compensation for creator work.", terms, signals, flags)
    if affiliate:
        return RuleResult("affiliate", 0.88, "The body describes commission or tracked referrals.", terms, signals, flags)
    if explicit_gift or gift or disguised:
        return RuleResult("gifted", 0.85, "The offer proposes product or creator content without a fee.", terms, signals, flags)
    if spam:
        return RuleResult("spam", 0.84, "The body follows a bulk mailing or newsletter format.", terms, signals, flags)
    if "free_mail_sender" in signal_names:
        reason = "The body lacks a clear offer and the sender uses a public mail domain."
    else:
        reason = "The rules found no clear paid, gifted, affiliate, bulk-mail or scam signal."
    return RuleResult(None, 0.4, reason, terms, signals, flags)
