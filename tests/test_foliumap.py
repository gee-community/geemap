"""Tests for the foliumap module."""

import html
import unittest

import pandas as pd

import geemap  # noqa: F401 - exercise package import order before foliumap

try:
    import folium
    from geemap import foliumap

    FOLIUM_AVAILABLE = True
except ImportError:
    FOLIUM_AVAILABLE = False


@unittest.skipUnless(FOLIUM_AVAILABLE, "folium not available")
class FoliumapTest(unittest.TestCase):

    def test_add_circle_markers_from_xy_explicit_popup_and_tooltip(self):
        m = foliumap.Map(ee_initialize=False)
        df = pd.DataFrame(
            {
                "longitude": [-122.4, -73.9],
                "latitude": [37.8, 40.7],
                "city name": ["San Francisco", "New York"],
                "region": ["West Coast", "East Coast"],
            }
        )
        m.add_circle_markers_from_xy(
            df,
            x="longitude",
            y="latitude",
            popup=["city name"],
            tooltip=["region"],
        )
        markers = [
            child
            for child in m._children.values()
            if isinstance(child, folium.CircleMarker)
        ]
        self.assertEqual(len(markers), 2)
        self.assertEqual(markers[0].location, [37.8, -122.4])
        self.assertEqual(markers[1].location, [40.7, -73.9])

        popups = [
            child
            for marker in markers
            for child in marker._children.values()
            if isinstance(child, folium.Popup)
        ]
        tooltips = [
            child
            for marker in markers
            for child in marker._children.values()
            if isinstance(child, folium.Tooltip)
        ]
        self.assertEqual(len(popups), 2)
        self.assertEqual(len(tooltips), 2)

        popup0_html = html.unescape(popups[0].html.render())
        popup1_html = html.unescape(popups[1].html.render())
        self.assertIn("<b>city name</b>: San Francisco<br>", popup0_html)
        self.assertNotIn("West Coast", popup0_html)
        self.assertIn("<b>city name</b>: New York<br>", popup1_html)
        self.assertNotIn("East Coast", popup1_html)

        self.assertIn("<b>region</b>: West Coast<br>", tooltips[0].text)
        self.assertNotIn("San Francisco", tooltips[0].text)
        self.assertIn("<b>region</b>: East Coast<br>", tooltips[1].text)
        self.assertNotIn("New York", tooltips[1].text)

    def test_add_circle_markers_from_xy_default_popup_and_no_tooltip(self):
        m = foliumap.Map(ee_initialize=False)
        df = pd.DataFrame(
            {
                "longitude": [-122.4, -73.9],
                "latitude": [37.8, 40.7],
                "city name": ["San Francisco", "New York"],
                "region": ["West Coast", "East Coast"],
            }
        )
        m.add_circle_markers_from_xy(
            df,
            x="longitude",
            y="latitude",
            popup=None,
            tooltip=None,
        )
        markers = [
            child
            for child in m._children.values()
            if isinstance(child, folium.CircleMarker)
        ]
        self.assertEqual(len(markers), 2)
        for marker, city, region in zip(
            markers, ["San Francisco", "New York"], ["West Coast", "East Coast"]
        ):
            popups = [
                c for c in marker._children.values() if isinstance(c, folium.Popup)
            ]
            tooltips = [
                c for c in marker._children.values() if isinstance(c, folium.Tooltip)
            ]
            self.assertEqual(len(popups), 1)
            self.assertEqual(len(tooltips), 0)
            popup_html = html.unescape(popups[0].html.render())
            self.assertIn(f"<b>city name</b>: {city}<br>", popup_html)
            self.assertIn(f"<b>region</b>: {region}<br>", popup_html)
            self.assertIn("<b>longitude</b>:", popup_html)
            self.assertIn("<b>latitude</b>:", popup_html)


if __name__ == "__main__":
    unittest.main()
