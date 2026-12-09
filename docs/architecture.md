# Energy Asset Search Architecture

## Catalog model

The index represents a normalized **current asset catalogue**, not a
chronological event stream. Each document has a stable asset ID, display name,
energy technology, region, operator, lifecycle status, optional capacity in kW,
description, and tags. Controlled technology and status values catch common
input errors. Optional fields default to an empty description, empty tags, and
unknown capacity.

## Indexing path

`index_asset()` validates the full document and tokenizes its searchable
fields. Unicode normalization case-folds text, decomposes accents, removes
combining marks, and retains Unicode letters/numbers. In a single SQLite
transaction, the catalog document is upserted, old terms are removed, and new
field-tagged terms are inserted. A failed write does not leave a partially
updated index. `remove_asset()` deletes the catalog entry and dependent terms.

## Query and ranking

Queries are tokenized using the same normalization as indexed values. Each
candidate matches at least one query term; matches for additional terms add to
its score. Each match receives an inverse-document-frequency factor and a
field-specific weight: name and technology matches rank above region, tags,
operator, ID, description, and status matches. A full normalized name phrase
receives a small exact-match bonus. Optional technology, region, and status
filters are applied before ranking. Results sort by descending score, then
asset ID for stable ties; callers can request 1-100 results.

## Storage, safety, and scope

SQLite is the only persistence dependency. The index is local to the supplied
database path; `:memory:` creates an isolated in-memory catalog for the demo
and tests. SQL values are parameterized, document validation occurs before
writes, and there are no outbound network calls or external credentials.

Search quality is intentionally transparent and modest: it does not implement
stemming, typo tolerance, semantic retrieval, or distributed indexing. It does
not preserve history or establish event provenance; those belong in the
companion append-only ledger.
