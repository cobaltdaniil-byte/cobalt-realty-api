# Seller classification policy

## Canonical classes

- `private_owner`: private individual offering their own property.
- `agent`: individual realtor, broker or intermediary.
- `agency`: real-estate agency or brokerage company.
- `developer`: developer/builder offering its own inventory.
- `unknown`: insufficient or conflicting evidence.

Unknown must never be treated as a private owner.

## Evidence order

1. Explicit seller label supplied by the source platform, after a source-specific mapping.
2. Profile and legal-entity identity.
3. Clear profile/description phrases such as "риелтор", "агентство недвижимости", "от собственника" or "от застройщика".
4. Seller activity: unique properties per source account over a rolling 30-day window, after cross-source duplicate listings have been consolidated.
5. Regional spread and repeated activity as supporting evidence.

## Activity thresholds — launch heuristics, not universal facts

- 1–3 unique properties / 30 days: volume alone does not imply an agent.
- 4–7: insufficient by itself; use other evidence or leave unknown.
- 5+ across 2+ regions: review signal, not automatic proof.
- 8+ across 2+ regions: likely professional intermediary; keep evidence/review state.
- 18+ unique properties / 30 days: strong agent-activity signal.

When a source explicitly says "owner" but independent evidence strongly contradicts it, preserve both facts, set a conflict/review flag, and exclude that seller from the confirmed-private filter. Explicit developer evidence takes precedence over volume; developers may legitimately publish large inventories.

## Counting rules

Never count raw listing rows. Count unique property objects after duplicates are reconciled. The first grouping key is the source account ID. Cross-source contact matching is allowed only when reliable and lawful. Do not merge unrelated accounts solely because a shared phone number appears.

## Customer filters

- "Only private owners" includes only confirmed `private_owner` records with `needs_review=false`.
- Agent, agency and developer classes can be hidden.
- Unknown sellers remain excluded from a private-owner-only result.
- Keep the class, confidence, review status, reasons, evidence and rule version so decisions can be explained and recalculated.

## Privacy and compliance

Store only seller/contact data needed for source mapping, deduplication and classification. Prefer source account IDs and keyed contact fingerprints. Raw phone/contact values require a lawful basis, access controls, retention limits and appropriate security. A publicly visible phone number does not grant blanket permission for unlimited reuse.
