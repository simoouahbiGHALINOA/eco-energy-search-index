import unittest

from eco_energy_search_index import EnergyAssetSearchIndex


def solar_asset(asset_id: str = "solar-north-01") -> dict[str, object]:
    return {
        "asset_id": asset_id,
        "name": "North Ridge Solar Farm",
        "technology": "solar",
        "region": "Qu\u00e9bec North",
        "operator": "ECO Generation",
        "status": "active",
        "capacity_kw": 5200,
        "description": "Utility-scale photovoltaic generation",
        "tags": ["renewable", "utility"],
    }


def wind_asset() -> dict[str, object]:
    return {
        "asset_id": "wind-coast-02",
        "name": "Coastal Wind Array",
        "technology": "wind",
        "region": "Coast",
        "operator": "ECO Generation",
        "status": "maintenance",
        "capacity_kw": 8400,
        "description": "Offshore wind turbine array",
        "tags": ["renewable", "offshore"],
    }


class AssetSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.index = EnergyAssetSearchIndex(":memory:")
        self.index.index_asset(solar_asset())
        self.index.index_asset(wind_asset())

    def tearDown(self) -> None:
        self.index.close()

    def test_normalizes_and_ranks_asset_catalog_searches(self) -> None:
        hits = self.index.search("SOLAR photovoltaic")

        self.assertEqual([hit.asset.asset_id for hit in hits], ["solar-north-01"])
        self.assertEqual(hits[0].matched_terms, ("solar", "photovoltaic"))
        self.assertEqual(hits[0].asset.capacity_kw, 5200.0)
        self.assertEqual(self.index.count(), 2)

    def test_filters_are_applied_before_ranking(self) -> None:
        hits = self.index.search("renewable", technology="wind", status="maintenance")

        self.assertEqual([hit.asset.asset_id for hit in hits], ["wind-coast-02"])
        self.assertEqual(self.index.search("renewable", region="Nowhere"), [])

    def test_multi_term_query_returns_any_matching_asset(self) -> None:
        hits = self.index.search("photovoltaic offshore")

        self.assertEqual(
            {hit.asset.asset_id for hit in hits},
            {"solar-north-01", "wind-coast-02"},
        )
        self.assertEqual(
            {hit.asset.asset_id: hit.matched_terms for hit in hits},
            {
                "solar-north-01": ("photovoltaic",),
                "wind-coast-02": ("offshore",),
            },
        )

    def test_unicode_normalization_and_deterministic_ties(self) -> None:
        french = self.index.search("quebec")
        self.assertEqual([hit.asset.asset_id for hit in french], ["solar-north-01"])

        self.index.index_asset(
            {
                **solar_asset("solar-north-02"),
                "name": "North Ridge Solar Farm",
            }
        )
        tied = self.index.search("solar", technology="solar")
        self.assertEqual(
            [hit.asset.asset_id for hit in tied],
            ["solar-north-01", "solar-north-02"],
        )

    def test_upsert_replaces_old_terms_and_remove_cleans_catalog(self) -> None:
        updated = solar_asset()
        updated["name"] = "North Ridge Battery Storage"
        updated["technology"] = "battery"
        updated["capacity_kw"] = 7000
        updated["description"] = "Battery storage and grid balancing"
        self.index.index_asset(updated)

        self.assertEqual(self.index.search("photovoltaic"), [])
        self.assertEqual(self.index.get_asset("solar-north-01").technology, "battery")
        self.assertTrue(self.index.remove_asset("solar-north-01"))
        self.assertFalse(self.index.remove_asset("solar-north-01"))
        self.assertEqual(self.index.count(), 1)

    def test_rejects_invalid_assets_queries_and_limits(self) -> None:
        bad_capacity = solar_asset("solar-invalid")
        bad_capacity["capacity_kw"] = float("nan")
        bad_technology = solar_asset("solar-invalid-tech")
        bad_technology["technology"] = "imaginary"
        for asset in (bad_capacity, bad_technology):
            with self.subTest(asset=asset["asset_id"]), self.assertRaises(ValueError):
                self.index.index_asset(asset)
        for query, options in (("", {}), ("---", {}), ("solar", {"limit": 0})):
            with self.subTest(query=query, options=options), self.assertRaises(
                ValueError
            ):
                self.index.search(query, **options)


if __name__ == "__main__":
    unittest.main()
