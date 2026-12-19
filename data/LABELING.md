# Receipts Inbox labeling guide

The 64 emails are fictional outreach to Mara Vale. Sender addresses, including lookalikes and the fictional free-mail provider, all use `.example`. Gold annotations use the subject, sender fields, and body to judge the offer. Every gold term is quoted from the body.

## Category and abstention

- **`paid_deal`** covers guaranteed cash for content, including per-asset rates and a flat fee plus commission.
- **`gifted`** covers unconditional samples and product-only exchanges. A product’s retail value and store credit for the brand’s own goods are noncash. Gifts pitched as a collab, partnership, or ambassadorship get `disguised_gift`.
- **`affiliate`** covers commissions, revenue share, and per-conversion payments. A dollar-denominated bounty can still be a commission.
- **`spam`** covers untargeted newsletters, buyer solicitations, and irrelevant outreach. A seller’s price or reported revenue is unrelated to creator compensation.
- **`scam`** covers clear demands for creator-paid fees or deposits, credential verification, and fraudulent sender impersonation even when the scope reads like a paid deal.

Seven records set `should_abstain` to `true` and retain their most likely category. Each requires clarification about the pay, sender identity, contracting authority, or a disputed fee request. The note identifies the conflict. The downstream pipeline can route these examples to `needs_human`.

## Terms and reply questions

Use a short, verbatim span that preserves the material conditions, including date windows, payment triggers, and separately priced ad rights. Quote the fixed creation fee in a hybrid deal. Commission rates, product values, seller revenue, and charges to the creator do not fill `fee`. Concrete claims in suspected scams are recorded as stated. A vague or conflicting amount leaves `fee` blank. An explicit waiver such as “no exclusivity” fills its field. A term left for future agreement stays blank. Include a brand or named contact when the body identifies one.

For `paid_deal` and `affiliate`, `missing_terms` lists the absent fields among `fee`, `deliverables`, `timeline`, `usage_rights`, `exclusivity`, and `payment_terms`. For abstentions this list describes gaps for human review. The other categories use an empty list.

## Flags

Flag indefinite rights as `perpetual_usage` and creator-account ad rights with no incremental pay as `unpaid_whitelisting`. Use `broad_exclusivity` for sweeping restrictions across multiple product categories and `slow_payment` for Net 60 or longer. Mark a requested fee before contracting, shipping, or payout as `upfront_fee`, a push to switch to private chat as `off_platform_move`, and an imitative sender domain as `lookalike_domain`. Use `credential_request` for passwords, sign-in codes, or recovery codes, and `urgency_pressure` for a short deadline paired with a threatened loss of the deal, shipment, or payment.
