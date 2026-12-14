"""Tests for the foliumap module."""

import unittest

import pandas as pd

try:
    import folium
    from geemap import foliumap

    FOLIUM_AVAILABLE = True
except ImportError:
    FOLIUM_AVAILABLE = False


@unittest.skipUnless(FOLIUM_AVAILABLE, "folium not available")
class FoliumapTest(unittest.TestCase):

    def test_add_circle_markers_from_xy(self):
        m = foliumap.Map(ee_initialize=False)
        df = pd.DataFrame(
            {
                "longitude": [-122.4, -73.9],
                "latitude": [37.8, 40.7],
                "city name": ["San Francisco", "New York"],
            }
        )
        m.add_circle_markers_from_xy(
            df,
            x="longitude",
            y="latitude",
            popup=["city name"],
            tooltip=["city name"],
        )
        markers = [
            child
            for child in m._children.values()
            if isinstance(child, folium.CircleMarker)
        ]
        self.assertEqual(len(markers), 2)
        self.assertEqual(markers[0].location, [37.8, -122.4])
        self.assertEqual(markers[1].location, [40.7, -73.9])
        rendered = m.get_root().render()
        self.assertIn("San Francisco", rendered)
        self.assertIn("New York", rendered)


if __name__ == "__main__":
    unittest.main()
