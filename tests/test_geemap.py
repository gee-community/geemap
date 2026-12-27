#!/usr/bin/env python
"""Tests for `geemap` package."""

import importlib
import unittest

import folium
import geemap
import ipyleaflet


class TestGeemap(unittest.TestCase):
    """Tests for `geemap` package."""

    def test_map(self):
        m = geemap.Map(ee_initialize=False)
        self.assertIsInstance(m, ipyleaflet.Map)

    def test_foliumap_import_and_reload(self):
        from geemap import foliumap

        self.assertGreater(len(foliumap.basemaps), 0)
        m = foliumap.Map(ee_initialize=False)
        self.assertIsInstance(m, folium.Map)

        reloaded = importlib.reload(foliumap)
        self.assertGreater(len(reloaded.basemaps), 0)
        m_reloaded = reloaded.Map(ee_initialize=False)
        self.assertIsInstance(m_reloaded, folium.Map)


if __name__ == "__main__":
    unittest.main()
