"""Offline searchable catalog for normalized energy assets."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_TECHNOLOGIES = {
    "solar",
    "wind",
    "hydro",
    "geothermal",
    "battery",
    "biomass",
    "nuclear",
    "grid",
    "other",
}
_STATUSES = {"planned", "active", "maintenance", "retired"}
_FIELD_WEIGHTS = {
    "name": 5.0,
    "technology": 4.0,
    "region": 3.2,
    "tags": 2.8,
    "operator": 2.0,
    "asset_id": 1.5,
    "description": 0.8,
    "status": 0.6,
}


def _identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must be a 1-128 character identifier")
    return value


def _text(value: object, field: str, maximum: int, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be text")
    normalized = value.strip()
    if (required and not normalized) or len(normalized) > maximum:
        raise ValueError(f"{field} must be non-empty and at most {maximum} characters")
    return normalized


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    normalized = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(_TOKEN.findall(normalized))


@dataclass(frozen=True)
class EnergyAsset:
    """Canonical asset document indexed by the local search engine."""

    asset_id: str
    name: str
    technology: str
    region: str
    operator: str
    status: str
    capacity_kw: float | None = None
    description: str = ""
    tags: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> EnergyAsset:
        if any(not isinstance(key, str) for key in value):
            raise ValueError("asset field names must be strings")
        allowed = {
            "asset_id",
            "name",
            "technology",
            "region",
            "operator",
            "status",
            "capacity_kw",
            "description",
            "tags",
        }
        unknown = set(value) - allowed
        missing = {"asset_id", "name", "technology", "region", "operator", "status"} - set(
            value
        )
        if unknown or missing:
            raise ValueError(
                f"asset fields mismatch (missing={sorted(missing)}, "
                f"unknown={sorted(unknown)})"
            )
        technology = _text(value["technology"], "technology", 32).casefold()
        if technology not in _TECHNOLOGIES:
            raise ValueError(f"technology must be one of {sorted(_TECHNOLOGIES)}")
        status = _text(value["status"], "status", 24).casefold()
        if status not in _STATUSES:
            raise ValueError(f"status must be one of {sorted(_STATUSES)}")
        capacity = value.get("capacity_kw")
        if capacity is not None:
            if isinstance(capacity, bool) or not isinstance(capacity, (int, float)):
                raise ValueError("capacity_kw must be finite and >= 0")
            try:
                finite_capacity = math.isfinite(capacity)
            except OverflowError:
                finite_capacity = False
            if not finite_capacity or capacity < 0:
                raise ValueError("capacity_kw must be finite and >= 0")
            capacity = float(capacity)
        description = _text(
            value.get("description", ""), "description", 2000, required=False
        )
        raw_tags = value.get("tags", ())
        if not isinstance(raw_tags, (list, tuple)) or len(raw_tags) > 32:
            raise ValueError("tags must be a list of at most 32 strings")
        tags = tuple(_text(tag, "tag", 64) for tag in raw_tags)
        return cls(
            asset_id=_identifier(value["asset_id"], "asset_id"),
            name=_text(value["name"], "name", 160),
            technology=technology,
            region=_text(value["region"], "region", 100),
            operator=_text(value["operator"], "operator", 120),
            status=status,
            capacity_kw=capacity,
            description=description,
            tags=tags,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "technology": self.technology,
            "region": self.region,
            "operator": self.operator,
            "status": self.status,
            "capacity_kw": self.capacity_kw,
            "description": self.description,
            "tags": list(self.tags),
        }

    def indexed_fields(self) -> dict[str, str]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "technology": self.technology,
            "region": self.region,
            "operator": self.operator,
            "status": self.status,
            "description": self.description,
            "tags": " ".join(self.tags),
        }


@dataclass(frozen=True)
class SearchHit:
    asset: EnergyAsset
    score: float
    matched_terms: tuple[str, ...]


class EnergyAssetSearchIndex:
    """Store normalized asset records and a weighted, deterministic term index."""

    def __init__(self, database: str | Path) -> None:
        self._use_uri = str(database) == ":memory:"
        self.database = (
            f"file:energy-search-{uuid4().hex}?mode=memory&cache=shared"
            if self._use_uri
            else str(database)
        )
        self._keeper = (
            sqlite3.connect(self.database, uri=True) if self._use_uri else None
        )
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT PRIMARY KEY,
                    technology TEXT NOT NULL,
                    region TEXT NOT NULL,
                    status TEXT NOT NULL,
                    document TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS asset_terms (
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
                    field TEXT NOT NULL,
                    token TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    PRIMARY KEY (asset_id, field, position)
                );
                CREATE INDEX IF NOT EXISTS asset_terms_by_token
                    ON asset_terms(token, asset_id);
                CREATE INDEX IF NOT EXISTS assets_by_filters
                    ON assets(technology, region, status);
                """
            )
            connection.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            self.database, timeout=10, uri=self._use_uri
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def close(self) -> None:
        """Release the in-memory database anchor, if one is in use."""
        if self._keeper is not None:
            self._keeper.close()
            self._keeper = None

    def index_asset(self, asset: EnergyAsset | Mapping[str, object]) -> None:
        """Insert or replace a catalog entry and its terms atomically."""
        normalized = EnergyAsset.from_mapping(
            asset.as_dict() if isinstance(asset, EnergyAsset) else asset
        )
        fields = normalized.indexed_fields()
        tokens = [
            (normalized.asset_id, field, token, position)
            for field, text in fields.items()
            for position, token in enumerate(_TOKEN.findall(_normalize(text)))
        ]
        document = json.dumps(
            normalized.as_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT INTO assets(asset_id, technology, region, status, document) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(asset_id) DO UPDATE SET "
                "technology=excluded.technology, region=excluded.region, "
                "status=excluded.status, document=excluded.document",
                (
                    normalized.asset_id,
                    normalized.technology,
                    normalized.region,
                    normalized.status,
                    document,
                ),
            )
            connection.execute(
                "DELETE FROM asset_terms WHERE asset_id = ?", (normalized.asset_id,)
            )
            connection.executemany(
                "INSERT INTO asset_terms(asset_id, field, token, position) "
                "VALUES (?, ?, ?, ?)",
                tokens,
            )

    def remove_asset(self, asset_id: str) -> bool:
        """Remove an asset and all associated search terms."""
        validated_id = _identifier(asset_id, "asset_id")
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM assets WHERE asset_id = ?", (validated_id,)
            )
            return cursor.rowcount > 0

    def get_asset(self, asset_id: str) -> EnergyAsset | None:
        """Return one normalized catalog entry, if present."""
        validated_id = _identifier(asset_id, "asset_id")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT document FROM assets WHERE asset_id = ?", (validated_id,)
            ).fetchone()
        return None if row is None else EnergyAsset.from_mapping(json.loads(row["document"]))

    def search(
        self,
        query: str,
        *,
        technology: str | None = None,
        region: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[SearchHit]:
        """Search normalized fields with field weighting and exact filters."""
        if not isinstance(query, str) or len(query) > 256:
            raise ValueError("query must be text of at most 256 characters")
        query_terms = tuple(dict.fromkeys(_TOKEN.findall(_normalize(query))))
        if not query_terms:
            raise ValueError("query must contain at least one searchable term")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100")
        filters = {"technology": technology, "region": region, "status": status}
        where: list[str] = []
        parameters: list[object] = []
        for field, value in filters.items():
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{field} filter must be non-empty text")
                if field == "technology" and value.casefold() not in _TECHNOLOGIES:
                    raise ValueError(f"unsupported technology filter: {value}")
                if field == "status" and value.casefold() not in _STATUSES:
                    raise ValueError(f"unsupported status filter: {value}")
                where.append(f"a.{field} = ?")
                parameters.append(value.strip().casefold() if field != "region" else value.strip())
        placeholders = ",".join("?" for _ in query_terms)
        conditions = where + [f"t.token IN ({placeholders})"]
        conditions_sql = " AND ".join(conditions)
        with self._connect() as connection:
            total_assets = connection.execute(
                "SELECT COUNT(*) AS count FROM assets AS a"
                + ("" if not where else " WHERE " + " AND ".join(where)),
                parameters,
            ).fetchone()["count"]
            if not total_assets:
                return []
            rows = connection.execute(
                "SELECT t.asset_id, t.field, t.token, a.document "
                "FROM asset_terms AS t JOIN assets AS a USING (asset_id)"
                + " WHERE "
                + conditions_sql,
                parameters + list(query_terms),
            ).fetchall()
            document_frequency_rows = connection.execute(
                "SELECT t.token, COUNT(DISTINCT t.asset_id) AS count "
                "FROM asset_terms AS t JOIN assets AS a USING (asset_id) WHERE "
                + conditions_sql
                + " GROUP BY t.token",
                parameters + list(query_terms),
            ).fetchall()
        if not rows:
            return []
        document_frequency = {
            row["token"]: row["count"] for row in document_frequency_rows
        }
        occurrences: dict[str, Counter[str]] = defaultdict(Counter)
        documents: dict[str, str] = {}
        for row in rows:
            occurrences[row["asset_id"]][row["token"] + "\0" + row["field"]] += 1
            documents[row["asset_id"]] = row["document"]
        hits: list[SearchHit] = []
        for asset_id, counts in occurrences.items():
            asset = EnergyAsset.from_mapping(json.loads(documents[asset_id]))
            matched = {
                term
                for term in query_terms
                if any(key.startswith(term + "\0") for key in counts)
            }
            score = 0.0
            for term in matched:
                df = document_frequency.get(term, 0)
                inverse_frequency = math.log1p(
                    (total_assets - df + 0.5) / (df + 0.5)
                )
                for field, weight in _FIELD_WEIGHTS.items():
                    frequency = counts.get(term + "\0" + field, 0)
                    if frequency:
                        score += weight * (1 + math.log(frequency)) * inverse_frequency
            normalized_query = _normalize(query)
            if normalized_query and normalized_query in _normalize(asset.name):
                score += 5.0
            hits.append(
                SearchHit(asset, score, tuple(term for term in query_terms if term in matched))
            )
        hits.sort(key=lambda hit: (-hit.score, hit.asset.asset_id))
        return hits[:limit]

    def count(self) -> int:
        """Return the number of indexed catalog records."""
        with self._connect() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0])


__all__ = ["EnergyAsset", "EnergyAssetSearchIndex", "SearchHit"]
