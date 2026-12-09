"""Build and query a small offline renewable-asset catalog."""

from . import EnergyAssetSearchIndex


def main() -> None:
    index = EnergyAssetSearchIndex(":memory:")
    index.index_asset(
        {
            "asset_id": "solar-north-01",
            "name": "North Ridge Solar Farm",
            "technology": "solar",
            "region": "North",
            "operator": "ECO Generation",
            "status": "active",
            "capacity_kw": 5200,
            "description": "Utility-scale photovoltaic generation site",
            "tags": ["renewable", "utility"],
        }
    )
    index.index_asset(
        {
            "asset_id": "wind-coast-02",
            "name": "Coastal Wind Array",
            "technology": "wind",
            "region": "Coast",
            "operator": "ECO Generation",
            "status": "active",
            "capacity_kw": 8400,
            "description": "Offshore wind turbines",
            "tags": ["renewable", "offshore"],
        }
    )
    for hit in index.search("solar utility", region="North"):
        print(
            f"{hit.asset.asset_id}: {hit.asset.name} "
            f"(score={hit.score:.2f}; matched={', '.join(hit.matched_terms)})"
        )


if __name__ == "__main__":
    main()
