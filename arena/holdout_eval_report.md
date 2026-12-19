# Receipts Inbox evaluation

Emails: holdout_emails.jsonl · Gold: holdout_gold.jsonl · Answers: holdout_answers.json

- Category accuracy was **20/24 (83.3%)**.
- The abstain rate was **7/24 (29.2%)**.
- Abstain precision was **3/7 (42.9%)**.
- Receipt verification passed for **53/53 (100.0%)**.

The gold abstain flag maps the expected result to `needs_human`. Receipt verification rechecks each output deal-term receipt against the original body. A dash means the denominator was zero.

## Per-category precision and recall

| Category | Precision | Recall | Gold count |
| --- | ---: | ---: | ---: |
| paid_deal | 100.0% | 57.1% | 7 |
| gifted | 100.0% | 100.0% | 4 |
| affiliate | 100.0% | 66.7% | 3 |
| spam | 100.0% | 100.0% | 3 |
| scam | 100.0% | 100.0% | 4 |
| needs_human | 42.9% | 100.0% | 3 |

## Confusion matrix

Rows are gold labels. Columns are predictions.

| Gold / predicted | paid_deal | gifted | affiliate | spam | scam | needs_human |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| paid_deal | 4 | 0 | 0 | 0 | 0 | 3 |
| gifted | 0 | 4 | 0 | 0 | 0 | 0 |
| affiliate | 0 | 0 | 2 | 0 | 0 | 1 |
| spam | 0 | 0 | 0 | 3 | 0 | 0 |
| scam | 0 | 0 | 0 | 0 | 4 | 0 |
| needs_human | 0 | 0 | 0 | 0 | 0 | 3 |

## Term scoring

Exact match ignores case and whitespace and equates simple USD spellings. Partial match requires at least two shared words and 60% overlap over the union of words, with no conflicting numeric tokens when both sides contain numbers. Fees are scored on exact match. Both-blank rows are excluded from match rates.

| Term | Exact | Partial only | Scored | Both blank | Missing | Unexpected | Different |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| fee | 3 (21.4%) | 0 (0.0%) | 14 | 10 | 1 | 4 | 6 |
| deliverables | 4 (28.6%) | 0 (0.0%) | 14 | 10 | 0 | 4 | 6 |
| timeline | 3 (33.3%) | 2 (22.2%) | 9 | 15 | 0 | 3 | 1 |
| usage_rights | 1 (33.3%) | 0 (0.0%) | 3 | 21 | 0 | 0 | 2 |
| exclusivity | 2 (50.0%) | 1 (25.0%) | 4 | 20 | 0 | 1 | 0 |
| payment_terms | 3 (27.3%) | 2 (18.2%) | 11 | 13 | 1 | 2 | 3 |
| brand_name | 0 (0.0%) | 0 (0.0%) | 1 | 23 | 0 | 1 | 0 |
| contact_name | 0 (—) | 0 (—) | 0 | 24 | 0 | 0 | 0 |

Across all scored terms, **16/56 exact (28.6%)**, **5/56 partial only (8.9%)**.

## Misses and rejected candidates

| Email | Differences | Pipeline reason | Gold note |
| --- | --- | --- | --- |
| H001 | Blank terms: expected none, got deliverables, exclusivity, fee, timeline, usage_rights · payment_terms (unexpected): expected None, got 'payment on offer and no obligation to post anything' | The email explicitly states it is a gift with no payment or obligation to post. | Product-only offer that explicitly says there is no payment and no posting obligation; a plain gift with no collab wording. |
| H002 | Blank terms: expected none, got deliverables, exclusivity, fee, payment_terms, timeline, usage_rights · brand_name (unexpected): expected None, got 'Peakline Media Ltd' | The email is an automated fitness newsletter and promotional mailing rather than creator outreach. | Mass newsletter with a sale promo and an unsubscribe footer; no individual offer to the creator. |
| H004 | Category: expected affiliate, got needs_human · Abstain: expected False, got True · Unexpected flags: lookalike_domain · Blank terms: expected deliverables, exclusivity, timeline, usage_rights, got deliverables, exclusivity, fee, timeline, usage_rights · fee (missing): expected '15% commission on every sale', got None · payment_terms (partial): expected 'paid out on the 5th of each month', got 'commissions are paid out on the 5th of each month' | Check first: sender address priya@loomfit-affiliates.example uses a lookalike domain instead of the main brand domain | Commission-only program with a link and discount code; no flat fee and no required content. |
| H005 | Blank terms: expected none, got deliverables, exclusivity, payment_terms, timeline, usage_rights · fee (unexpected): expected None, got 3000 | Scam markers in message or sender: upfront fee. | Asks the creator to pay a deposit first, sends from northpeak-partners.example while naming northpeak.example as the official site, and sets a 24-hour deadline. |
| H006 | fee (different): expected 'two thousand dollars', got 2000 · timeline (partial): expected 'by next Friday', got 'posted by next Friday' | The email clearly offers a $2,000 cash fee for two Reels with specific deliverables and timeline. | Paid offer whose fee is written in words and whose deadline is relative; usage, exclusivity and payment terms are not stated. |
| H007 | Blank terms: expected none, got deliverables, exclusivity, fee, payment_terms, timeline, usage_rights | The body states both a paid offer and product-only or unpaid terms. | Product-only today but a paid partnership is hinted without a number; gifted and paid_deal signals genuinely conflict, so a person should decide. |
| H008 | Blank terms: expected none, got deliverables, exclusivity, fee, payment_terms, timeline, usage_rights | Bulk outreach from an industrial manufacturer promoting PVC pipe fittings and OEM services. | Mass B2B outreach for products irrelevant to a fitness creator; no offer to the creator. |
| H009 | Category: expected paid_deal, got needs_human · Abstain: expected False, got True · Blank terms: expected exclusivity, usage_rights, got usage_rights · fee (different): expected '$900 per video', got 900 · deliverables (different): expected 'two videos', got 'two videos (one unboxing, one "gym bag" routine)' · timeline (partial): expected 'by the end of January', got 'posted by the end of January' · exclusivity (unexpected): expected None, got "exclusivity - we haven't settled that internally" · payment_terms (different): expected 'Net 45', got 'paid Net 45 after each video goes live' | Check first: Unresolved reuse rights and category exclusivity terms | The $480,000 is the brand's own sales, the real fee is $900 per video; reuse and exclusivity are explicitly unsettled, so they stay blank. |
| H010 | Blank terms: expected none, got exclusivity, fee, payment_terms, timeline, usage_rights · deliverables (different): expected 'one Reel and 3 stories', got 'one Reel and 3 stories showing how you use it in your routine' | The email offers free products in exchange for content without mentioning any cash compensation. | Calls itself a collab and long-term partnership but the only compensation is a kit; the $240 is retail value, not a fee. |
| H011 | Unexpected flags: upfront_fee · Blank terms: expected none, got deliverables, exclusivity, payment_terms, timeline, usage_rights · fee (unexpected): expected None, got 1250 | Scam markers in message or sender: credential request. | Asks for the password and a one-time code on vaultpay-secure.example, a lookalike of the official vaultpay.example, with a 12-hour deadline. |
| H012 | Category: expected paid_deal, got needs_human · Abstain: expected False, got True · Unexpected flags: unpaid_whitelisting, urgency_pressure · Blank terms: expected exclusivity, timeline, got exclusivity · deliverables (different): expected '1 YouTube integration (60-90 sec)', got '1 YouTube integration (60-90 sec) in the next long video' · timeline (unexpected): expected None, got 'next long video' · usage_rights (different): expected 'on all of its channels and in paid ads in perpetuity', got 'Vantage Trail may use the video and cuts of it on all of its channels and in paid ads in perpetuity.' | Check first: Sender name Rafael Ibsen in 'from_email' conflicts with forwarded sender Sunny Park | Forwarded paid offer with typos; usage is perpetual including paid ads and payment is Net 60, and no timeline or exclusivity is given. |
| H013 | Blank terms: expected deliverables, timeline, usage_rights, got timeline, usage_rights · fee (different): expected '$8 for every new user who signs up', got '$8 per sign up' · deliverables (unexpected): expected None, got 'add link' · payment_terms (different): expected 'Net 60 after the end of each calendar month', got 'Net 60' | The email offers a commission-based referral program paying $8 per signup. | Per-signup referral payout with no fixed fee; payouts are Net 60, which triggers slow_payment, and exclusivity is negated. |
| H014 | Blank terms: expected none, got exclusivity, usage_rights · fee (unexpected): expected None, got 6000 · deliverables (unexpected): expected None, got '1 post' · timeline (unexpected): expected None, got 'today' · payment_terms (unexpected): expected None, got 'USDT to your wallet' | The email pushes to move communication to Telegram, requests crypto payment, and creates extreme urgency. | Moves the conversation to Telegram, proposes crypto payment, and pushes a same-day deadline. |
| H015 | Missing flags: unpaid_whitelisting · deliverables (different): expected '1 TikTok video', got '1 TikTok video, in the style of your "5-minute leg day" series' · usage_rights (different): expected 'Spark Ads authorization for 90 days, included at no extra charge', got 'Spark Ads authorization for 90 days' | The email outlines a clear paid deal with a specific cash fee, deliverables, timeline, and payment terms. | Paid deal where Spark Ads whitelisting for 90 days is included at no extra charge, which is unpaid whitelisting; exclusivity is not mentioned. |
| H016 | Missing flags: disguised_gift · Blank terms: expected none, got exclusivity, fee, payment_terms, timeline, usage_rights · deliverables (different): expected '2 posts a month', got '2 posts a month tagging @fuelhouse and using #FuelhouseSquad' | The email offers free products and a discount code in exchange for content, explicitly stating it is not a paid role. | Ambassador wording with monthly posting required in return for free product only; the body itself says it is not a paid role. |
| H017 | Unexpected flags: urgency_pressure | Check first: Fee promised but not stated ('the rate we discussed') | Refers to an agreed rate in a thread that is not included, so the offer type is probably paid but nothing can be extracted or verified. |
| H018 | Unexpected flags: urgency_pressure · fee (different): expected '$5,000 for the full partnership', got 5000 · exclusivity (partial): expected 'exclusive in the entire activewear and supplements categories for 12 months', got 'exclusive in the entire activewear and supplements categories for 12 months from signing' · payment_terms (partial): expected 'we pay within 15 days of receiving it', got 'invoice after each Reel; we pay within 15 days of receiving it' | Clear paid deal offering a cash fee for specific content deliverables. | Paid deal with category-wide 12-month exclusivity; 'end of next week' is a reply deadline, not the posting timeline, and usage rights are absent. |
| H019 | fee (different): expected 'up to $40 per referral', got 40 · deliverables (different): expected 'one dedicated Reel', got 'one dedicated Reel in the first month' · timeline (different): expected 'in the first month', got 'first month' · payment_terms (different): expected 'Payments are sent weekly', got 'weekly' | The email offers commission-based earnings per referral with no flat fee and requires one Reel, fitting the affiliate category. | Named a paid partnership but the body says there is no flat fee or base payment; earnings are per referral only. |
| H020 | Blank terms: expected none, got deliverables, exclusivity, fee, payment_terms, timeline, usage_rights | Mass promotional email offering digital agency services and website audits to fitness professionals. | Bulk service pitch to creators with an unsubscribe line; it sells to the creator rather than offering a deal. |
| H021 | Category: expected paid_deal, got needs_human · Abstain: expected False, got True · Blank terms: expected exclusivity, fee, payment_terms, timeline, usage_rights, got exclusivity, fee, payment_terms, usage_rights · timeline (unexpected): expected None, got 'Q1' | Check first: fee not stated; rates requested | Clearly a paid booking request, but the only dollar figure is the brand's own sales, so no fee is stated. |
| H022 | Blank terms: expected none, got exclusivity, fee, payment_terms, timeline, usage_rights · deliverables (unexpected): expected None, got 'No post required' | Brand is sending a complimentary product with no post requirement and no payment offered. | Honest product-only thank-you gift that says no post and no payment; no collab wording, so not disguised. |
| H023 | Blank terms: expected none, got exclusivity, payment_terms, timeline, usage_rights · fee (unexpected): expected None, got 2500 · deliverables (unexpected): expected None, got 'sponsored post' | The email asks the creator to pay an upfront customs clearance fee to receive the product kit and sponsored payment. | Dangles a $2,500 payment but requires the creator to wire a customs fee first, a classic advance-fee pattern. |
| H024 | Blank terms: expected deliverables, exclusivity, timeline, usage_rights, got deliverables, exclusivity, payment_terms, timeline, usage_rights · fee (different): expected '20% revenue share on every order', got 500 · payment_terms (missing): expected '$500 advance, recoupable against future commissions', got None | Check first: Recoupable advance terms: clarify how the $500 balance is handled if commissions do not reach $500 within 6 months | Revenue share is affiliate-like, but a recoupable $500 advance with an undefined shortfall could be a hidden fee or a draw; a person should read the terms. |
