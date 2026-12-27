"""Tests for the common module."""

import base64
import builtins
import concurrent.futures
import importlib.util
import io
import math
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock
import warnings
import zipfile

import ee
import ipywidgets
from PIL import Image
import psutil
import requests

from geemap import colormaps
from geemap import common
from tests import fake_ee


class CommonTest(unittest.TestCase):

    def _create_zip_with_tif(self, tif_name: str, content: bytes) -> bytes:
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr(tif_name, content)
        return zip_buffer.getvalue()

    @mock.patch.object(requests, "get")
    def test_ee_export_image_unzip(self, mock_get):
        """Tests ee_export_image with unzip=True."""
        mock_response = mock.Mock()
        mock_response.status_code = 200
        zip_content = self._create_zip_with_tif("test.tif", b"tif content")
        mock_response.iter_content.return_value = [zip_content]
        mock_get.return_value = mock_response

        image_mock = mock.MagicMock(spec=ee.Image)
        image_mock.getDownloadURL.return_value = "http://example.com/image.zip"
        image_mock.geometry.return_value = fake_ee.Geometry()

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = pathlib.Path(tmpdir) / "test.tif"
            common.ee_export_image(image_mock, filename, unzip=True, verbose=False)

            image_mock.getDownloadURL.assert_called_once()
            mock_get.assert_called_once_with(
                "http://example.com/image.zip", stream=True, timeout=300, proxies=None
            )
            self.assertTrue(filename.exists())
            with open(filename, "rb") as f:
                self.assertEqual(f.read(), b"tif content")
            filename_zip_path = pathlib.Path(tmpdir) / "test.zip"
            self.assertFalse(filename_zip_path.exists())

    @mock.patch.object(requests, "get")
    def test_ee_export_image_no_unzip(self, mock_get):
        """Tests ee_export_image with unzip=False."""
        mock_response = mock.Mock()
        mock_response.status_code = 200
        zip_content = self._create_zip_with_tif("test.tif", b"tif content")
        mock_response.iter_content.return_value = [zip_content]
        mock_get.return_value = mock_response

        image_mock = mock.MagicMock(spec=ee.Image)
        image_mock.getDownloadURL.return_value = "http://example.com/image.zip"
        image_mock.geometry.return_value = fake_ee.Geometry()

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = pathlib.Path(tmpdir) / "test.tif"
            common.ee_export_image(image_mock, filename, unzip=False, verbose=False)

            image_mock.getDownloadURL.assert_called_once()
            mock_get.assert_called_once_with(
                "http://example.com/image.zip", stream=True, timeout=300, proxies=None
            )
            filename_zip_path = pathlib.Path(tmpdir) / "test.zip"
            self.assertTrue(filename_zip_path.exists())
            with open(filename_zip_path, "rb") as f:
                self.assertEqual(f.read(), zip_content)
            self.assertFalse(filename.exists())

    # TODO: test_ee_export_image_collection
    # TODO: test_ee_export_image_to_drive
    # TODO: test_ee_export_image_to_asset
    # TODO: test_ee_export_image_to_cloud_storage
    # TODO: test_ee_export_image_collection_to_drive
    # TODO: test_ee_export_image_collection_to_asset
    # TODO: test_ee_export_image_collection_to_cloud_storage
    @mock.patch.object(requests, "get")
    def test_ee_export_geojson(self, mock_get):
        """Tests ee_export_geojson."""
        # Setup mock response
        mock_response = mock.Mock()
        mock_response.status_code = 200
        mock_response.iter_content.return_value = [b"geojson content"]
        mock_get.return_value = mock_response

        # Mock feature collection
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)
        collection_mock.first().propertyNames().getInfo.return_value = [
            "prop1",
            "prop2",
        ]
        collection_mock.getDownloadURL.return_value = "http://example.com/data.geojson"

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = str(pathlib.Path(tmpdir) / "test.geojson")

            # Valid export
            result = common.ee_export_geojson(collection_mock, filename)
            self.assertEqual(result, "geojson content")
            mock_get.assert_called_with(
                "http://example.com/data.geojson",
                stream=True,
                timeout=300,
                proxies=None,
            )

            # Valid export with explicit selectors
            result = common.ee_export_geojson(
                collection_mock, filename, selectors=["prop1"]
            )
            self.assertEqual(result, "geojson content")
            collection_mock.getDownloadURL.assert_called_with(
                filetype="geojson", selectors=["prop1"], filename="test"
            )

            # Invalid object
            self.assertIsNone(common.ee_export_geojson("not a collection", filename))

            # Invalid extension
            invalid_filename = str(pathlib.Path(tmpdir) / "test.shp")
            self.assertIsNone(
                common.ee_export_geojson(collection_mock, invalid_filename)
            )

            # Invalid selectors type
            self.assertIsNone(
                common.ee_export_geojson(collection_mock, filename, selectors="invalid")
            )

            # Invalid selector attributes
            self.assertIsNone(
                common.ee_export_geojson(
                    collection_mock, filename, selectors=["invalid_prop"]
                )
            )

            # Handle status code != 200
            mock_response_fail = mock.Mock()
            mock_response_fail.status_code = 404
            mock_response_fail.json.return_value = {"error": {"message": "Not Found"}}
            mock_get.return_value = mock_response_fail

            # This should retry with filter_polygons and fail gracefully
            collection_mock.map.return_value.getDownloadURL.return_value = (
                "http://example.com/data2.geojson"
            )
            self.assertIsNone(common.ee_export_geojson(collection_mock, filename))

    @mock.patch.object(zipfile, "ZipFile")
    @mock.patch.object(requests, "get")
    def test_ee_export_vector(self, mock_get, mock_zip):
        """Tests ee_export_vector."""
        # Setup mock response
        mock_response = mock.Mock()
        mock_response.status_code = 200
        mock_response.iter_content.return_value = [b"vector content"]
        mock_get.return_value = mock_response

        # Mock feature collection
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)
        collection_mock.first().propertyNames().getInfo.return_value = [
            "prop1",
            "prop2",
        ]
        collection_mock.getDownloadURL.return_value = "http://example.com/data.shp"

        # Test valid extensions
        with tempfile.TemporaryDirectory() as tmpdir:
            # SHP format
            filename = str(pathlib.Path(tmpdir) / "test.shp")
            common.ee_export_vector(collection_mock, filename)
            mock_get.assert_called_with(
                "http://example.com/data.shp", stream=True, timeout=300, proxies=None
            )
            self.assertTrue(mock_zip.called)

            # CSV format
            collection_mock.select.return_value = collection_mock
            filename_csv = str(pathlib.Path(tmpdir) / "test.csv")
            common.ee_export_vector(collection_mock, filename_csv)
            collection_mock.select.assert_called_with([".*"], None, False)

            # GeoJSON format
            filename_geojson = str(pathlib.Path(tmpdir) / "test.geojson")
            common.ee_export_vector(collection_mock, filename_geojson)

            # Invalid object type
            with self.assertRaisesRegex(
                ValueError, "ee_object must be an ee.FeatureCollection"
            ):
                common.ee_export_vector("not a collection", filename)

            # Invalid format
            filename_invalid = str(pathlib.Path(tmpdir) / "test.invalid")
            with self.assertRaisesRegex(
                ValueError, "The file type must be one of the following:"
            ):
                common.ee_export_vector(collection_mock, filename_invalid)

            # Invalid selectors type
            with self.assertRaisesRegex(ValueError, "selectors must be a list"):
                common.ee_export_vector(collection_mock, filename, selectors="invalid")

            # Invalid selector attributes
            with self.assertRaisesRegex(
                ValueError, "Attributes must be one chosen from:"
            ):
                common.ee_export_vector(
                    collection_mock, filename, selectors=["invalid_prop"]
                )

            # Request fails
            mock_response.status_code = 404
            mock_response.json.return_value = {"error": {"message": "Not Found"}}
            collection_mock.map.return_value.getDownloadURL.return_value = (
                "http://example.com/data2.shp"
            )
            with mock.patch.object(sys, "stdout", new_callable=io.StringIO):
                common.ee_export_vector(collection_mock, filename)

    @mock.patch.object(ee.batch.Export.table, "toDrive")
    def test_ee_export_vector_to_drive(self, mock_to_drive):
        """Tests ee_export_vector_to_drive."""
        mock_task = mock.MagicMock()
        mock_to_drive.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)

        common.ee_export_vector_to_drive(
            collection_mock,
            description="test_task",
            folder="test_folder",
            fileFormat="CSV",
        )

        mock_to_drive.assert_called_once_with(
            collection_mock,
            "test_task",
            "test_folder",
            None,
            "CSV",
            None,
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            ValueError, "The collection must be an ee.FeatureCollection"
        ):
            common.ee_export_vector_to_drive("not a collection", fileFormat="CSV")

        with self.assertRaisesRegex(ValueError, "The file type must be one"):
            common.ee_export_vector_to_drive(collection_mock, fileFormat="INVALID")

    @mock.patch.object(ee.batch.Export.table, "toAsset")
    @mock.patch.object(common, "ee_user_id")
    def test_ee_export_vector_to_asset(self, mock_ee_user_id, mock_to_asset):
        """Tests ee_export_vector_to_asset."""
        mock_ee_user_id.return_value = "projects/test-project"
        mock_task = mock.MagicMock()
        mock_to_asset.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)

        common.ee_export_vector_to_asset(
            collection_mock,
            description="test_task",
            assetId="my_asset",
        )

        mock_to_asset.assert_called_once_with(
            collection_mock,
            "test_task",
            "projects/test-project/my_asset",
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            ValueError, "The collection must be an ee.FeatureCollection"
        ):
            common.ee_export_vector_to_asset("not a collection")

    @mock.patch.object(ee.batch.Export.table, "toCloudStorage")
    def test_ee_export_vector_to_cloud_storage(self, mock_to_cloud_storage):
        """Tests ee_export_vector_to_cloud_storage."""
        mock_task = mock.MagicMock()
        mock_to_cloud_storage.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)

        common.ee_export_vector_to_cloud_storage(
            collection_mock,
            description="test_task",
            bucket="test_bucket",
            fileFormat="CSV",
        )

        mock_to_cloud_storage.assert_called_once_with(
            collection_mock,
            "test_task",
            "test_bucket",
            None,
            "CSV",
            None,
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            ValueError, "The collection must be an ee.FeatureCollection"
        ):
            common.ee_export_vector_to_cloud_storage(
                "not a collection", fileFormat="CSV"
            )

        with self.assertRaisesRegex(ValueError, "The file type must be one"):
            common.ee_export_vector_to_cloud_storage(
                collection_mock, fileFormat="INVALID"
            )

    @mock.patch.object(ee.batch.Export.table, "toFeatureView")
    def test_ee_export_vector_to_feature_view(self, mock_to_feature_view):
        """Tests ee_export_vector_to_feature_view."""
        mock_task = mock.MagicMock()
        mock_to_feature_view.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.FeatureCollection)

        common.ee_export_vector_to_feature_view(
            collection_mock,
            description="test_task",
            assetId="test_asset",
        )

        mock_to_feature_view.assert_called_once_with(
            collection_mock,
            "test_task",
            "test_asset",
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            ValueError, "The collection must be an ee.FeatureCollection"
        ):
            common.ee_export_vector_to_feature_view("not a collection")

    @mock.patch.object(ee.batch.Export.video, "toDrive")
    def test_ee_export_video_to_drive(self, mock_to_drive):
        """Tests ee_export_video_to_drive."""
        mock_task = mock.MagicMock()
        mock_to_drive.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.ImageCollection)

        common.ee_export_video_to_drive(
            collection_mock,
            description="test_task",
            folder="test_folder",
            framesPerSecond=30,
        )

        mock_to_drive.assert_called_once_with(
            collection_mock,
            "test_task",
            "test_folder",
            None,
            30,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            TypeError, "collection must be an ee.ImageCollection"
        ):
            common.ee_export_video_to_drive("not a collection")

    @mock.patch.object(ee.batch.Export.video, "toCloudStorage")
    def test_ee_export_video_to_cloud_storage(self, mock_to_cloud_storage):
        """Tests ee_export_video_to_cloud_storage."""
        mock_task = mock.MagicMock()
        mock_to_cloud_storage.return_value = mock_task
        collection_mock = mock.MagicMock(spec=ee.ImageCollection)

        common.ee_export_video_to_cloud_storage(
            collection_mock,
            description="test_task",
            bucket="test_bucket",
            framesPerSecond=30,
        )

        mock_to_cloud_storage.assert_called_once_with(
            collection_mock,
            "test_task",
            "test_bucket",
            None,
            30,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(
            TypeError, "collection must be an ee.ImageCollection"
        ):
            common.ee_export_video_to_cloud_storage("not a collection")

    @mock.patch.object(ee.batch.Export.map, "toCloudStorage")
    def test_ee_export_map_to_cloud_storage(self, mock_to_cloud_storage):
        """Tests ee_export_map_to_cloud_storage."""
        mock_task = mock.MagicMock()
        mock_to_cloud_storage.return_value = mock_task
        image_mock = mock.MagicMock(spec=ee.Image)

        common.ee_export_map_to_cloud_storage(
            image_mock,
            description="test_task",
            bucket="test_bucket",
            fileFormat="png",
        )

        mock_to_cloud_storage.assert_called_once_with(
            image_mock,
            "test_task",
            "test_bucket",
            "png",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        )
        mock_task.start.assert_called_once()

        with self.assertRaisesRegex(TypeError, "image must be an ee.Image"):
            common.ee_export_map_to_cloud_storage("not an image")

    def test_titiler_endpoint_init(self):
        # Default initialization
        endpoint = common.TitilerEndpoint()
        self.assertEqual(endpoint.endpoint, "https://giswqs-titiler-endpoint.hf.space")
        self.assertEqual(endpoint.name, "stac")
        self.assertEqual(endpoint.TileMatrixSetId, "WebMercatorQuad")

        # Custom initialization
        endpoint = common.TitilerEndpoint(
            endpoint="https://custom.endpoint.com",
            name="custom",
            TileMatrixSetId="CustomSet",
        )
        self.assertEqual(endpoint.endpoint, "https://custom.endpoint.com")
        self.assertEqual(endpoint.name, "custom")
        self.assertEqual(endpoint.TileMatrixSetId, "CustomSet")

    def test_titiler_endpoint_url_for_stac_item(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/WebMercatorQuad/tilejson.json"
        self.assertEqual(endpoint.url_for_stac_item(), expected)

    def test_titiler_endpoint_url_for_stac_assets(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/assets"
        self.assertEqual(endpoint.url_for_stac_assets(), expected)

    def test_titiler_endpoint_url_for_stac_bounds(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/bounds"
        self.assertEqual(endpoint.url_for_stac_bounds(), expected)

    def test_titiler_endpoint_url_for_stac_info(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/info"
        self.assertEqual(endpoint.url_for_stac_info(), expected)

    def test_titiler_endpoint_url_for_stac_info_geojson(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/info.geojson"
        self.assertEqual(endpoint.url_for_stac_info_geojson(), expected)

    def test_titiler_endpoint_url_for_stac_statistics(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/statistics"
        self.assertEqual(endpoint.url_for_stac_statistics(), expected)

    def test_titiler_endpoint_url_for_stac_pixel_value(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/point/10.0,20.0"
        self.assertEqual(endpoint.url_for_stac_pixel_value(10.0, 20.0), expected)

    def test_titiler_endpoint_url_for_stac_wmts(self):
        endpoint = common.TitilerEndpoint()
        expected = "https://giswqs-titiler-endpoint.hf.space/stac/WebMercatorQuad/WMTSCapabilities.xml"
        self.assertEqual(endpoint.url_for_stac_wmts(), expected)

    # TODO: test_PlanetaryComputerEndpoint

    def test_check_titiler_endpoint(self):
        """Tests check_titiler_endpoint."""
        self.assertEqual(
            common.check_titiler_endpoint(None),
            "https://giswqs-titiler-endpoint.hf.space",
        )
        self.assertEqual(common.check_titiler_endpoint("some_url"), "some_url")
        self.assertIsInstance(
            common.check_titiler_endpoint("pc"),
            common.PlanetaryComputerEndpoint,
        )
        self.assertIsInstance(
            common.check_titiler_endpoint("planetary-computer"),
            common.PlanetaryComputerEndpoint,
        )
        with mock.patch.dict(os.environ, {"TITILER_ENDPOINT": "planetary-computer"}):
            self.assertIsInstance(
                common.check_titiler_endpoint(None),
                common.PlanetaryComputerEndpoint,
            )
        with mock.patch.dict(os.environ, {"TITILER_ENDPOINT": "some_other_url"}):
            self.assertEqual(common.check_titiler_endpoint(None), "some_other_url")

    @mock.patch.object(requests, "get")
    def test_set_proxy(self, mock_get):
        """Tests set_proxy."""
        mock_response = mock.Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        common.set_proxy(port=8080, ip="192.168.1.1")
        self.assertEqual(os.environ["HTTP_PROXY"], "http://192.168.1.1:8080")
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://192.168.1.1:8080")
        mock_get.assert_called_with("https://earthengine.google.com/", timeout=300)

        # Test ip without http prefix.
        common.set_proxy(port=8080, ip="192.168.1.2")
        self.assertEqual(os.environ["HTTP_PROXY"], "http://192.168.1.2:8080")
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://192.168.1.2:8080")

        # Test default values.
        common.set_proxy()
        self.assertEqual(os.environ["HTTP_PROXY"], "http://127.0.0.1:1080")
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://127.0.0.1:1080")

        # Test connection failure.
        mock_response.status_code = 404
        mock_get.return_value = mock_response
        with mock.patch.object(sys, "stdout", new_callable=io.StringIO) as mock_stdout:
            common.set_proxy()
            self.assertIn("Failed to connect", mock_stdout.getvalue())

        del os.environ["HTTP_PROXY"]
        del os.environ["HTTPS_PROXY"]

    @mock.patch.object(os.path, "exists")
    def test_is_drive_mounted(self, mock_exists):
        """Tests is_drive_mounted."""
        mock_exists.return_value = True
        self.assertTrue(common.is_drive_mounted())
        mock_exists.assert_called_with("/content/drive/My Drive")

        mock_exists.return_value = False
        self.assertFalse(common.is_drive_mounted())
        mock_exists.assert_called_with("/content/drive/My Drive")

    @mock.patch.object(os.path, "exists")
    def test_credentials_in_drive(self, mock_exists):
        """Tests credentials_in_drive."""
        mock_exists.return_value = True
        self.assertTrue(common.credentials_in_drive())
        mock_exists.assert_called_with(
            "/content/drive/My Drive/.config/earthengine/credentials"
        )

        mock_exists.return_value = False
        self.assertFalse(common.credentials_in_drive())
        mock_exists.assert_called_with(
            "/content/drive/My Drive/.config/earthengine/credentials"
        )

    @mock.patch.object(os.path, "exists")
    def test_credentials_in_colab(self, mock_exists):
        """Tests credentials_in_colab."""
        mock_exists.return_value = True
        self.assertTrue(common.credentials_in_colab())
        mock_exists.assert_called_with("/root/.config/earthengine/credentials")

        mock_exists.return_value = False
        self.assertFalse(common.credentials_in_colab())
        mock_exists.assert_called_with("/root/.config/earthengine/credentials")

    @mock.patch.object(shutil, "copyfile")
    @mock.patch.object(os, "makedirs")
    @mock.patch.object(os.path, "exists")
    def test_copy_credentials_to_drive_exists(
        self, mock_exists, mock_makedirs, mock_copyfile
    ):
        """Tests copy_credentials_to_drive."""
        src = "/root/.config/earthengine/credentials"
        dst = "/content/drive/My Drive/.config/earthengine/credentials"
        dst_dir = "/content/drive/My Drive/.config/earthengine"

        # Case 1: Destination directory exists.
        mock_exists.return_value = True
        common.copy_credentials_to_drive()
        mock_exists.assert_called_with(dst_dir)
        mock_makedirs.assert_not_called()
        mock_copyfile.assert_called_with(src, dst)

    @mock.patch.object(shutil, "copyfile")
    @mock.patch.object(os, "makedirs")
    @mock.patch.object(os.path, "exists")
    def test_copy_credentials_to_drive_does_not_exist(
        self, mock_exists, mock_makedirs, mock_copyfile
    ):
        """Tests copy_credentials_to_drive."""
        src = "/root/.config/earthengine/credentials"
        dst = "/content/drive/My Drive/.config/earthengine/credentials"
        dst_dir = "/content/drive/My Drive/.config/earthengine"

        # Case 2: Destination directory does not exist.
        mock_exists.return_value = False
        common.copy_credentials_to_drive()
        mock_exists.assert_called_with(dst_dir)
        mock_makedirs.assert_called_once_with(dst_dir)
        mock_copyfile.assert_called_with(src, dst)

    @mock.patch.object(shutil, "copyfile")
    @mock.patch.object(os, "makedirs")
    @mock.patch.object(os.path, "exists")
    def test_copy_credentials_to_colab_exists(
        self, mock_exists, mock_makedirs, mock_copyfile
    ):
        """Tests copy_credentials_to_colab."""
        src = "/content/drive/My Drive/.config/earthengine/credentials"
        dst = "/root/.config/earthengine/credentials"
        dst_dir = "/root/.config/earthengine"

        # Case 1: Destination directory exists.
        mock_exists.return_value = True
        common.copy_credentials_to_colab()
        mock_exists.assert_called_with(dst_dir)
        mock_makedirs.assert_not_called()
        mock_copyfile.assert_called_with(src, dst)

    @mock.patch.object(shutil, "copyfile")
    @mock.patch.object(os, "makedirs")
    @mock.patch.object(os.path, "exists")
    def test_copy_credentials_to_colab_does_not_exist(
        self, mock_exists, mock_makedirs, mock_copyfile
    ):
        """Tests copy_credentials_to_colab."""
        src = "/content/drive/My Drive/.config/earthengine/credentials"
        dst = "/root/.config/earthengine/credentials"
        dst_dir = "/root/.config/earthengine"

        # Case 2: Destination directory does not exist.
        mock_exists.return_value = False
        common.copy_credentials_to_colab()
        mock_exists.assert_called_with(dst_dir)
        mock_makedirs.assert_called_once_with(dst_dir)
        mock_copyfile.assert_called_with(src, dst)

    # TODO: test_check_install
    # TODO: test_update_package
    # TODO: test_check_package
    # TODO: test_install_package
    # TODO: test_clone_repo
    # TODO: test_check_git_install
    # TODO: test_clone_github_repo
    # TODO: test_clone_google_repo
    # TODO: test_open_github
    # TODO: test_open_youtube
    # TODO: test_is_tool
    # TODO: test_open_image_from_url
    # TODO: test_show_image

    def test_show_html(self):
        # Test from file
        with mock.patch("os.path.exists", return_value=True):
            with mock.patch(
                "builtins.open",
                mock.mock_open(read_data="<html>test file content</html>"),
            ):
                widget = common.show_html("test.html")
                self.assertEqual(widget.value, "<html>test file content</html>")

        # Test from string
        with mock.patch("os.path.exists", return_value=False):
            widget = common.show_html("<html>test string</html>")
            self.assertEqual(widget.value, "<html>test string</html>")

    # TODO: test_has_transparency
    # TODO: test_upload_to_imgur
    # TODO: test_system_fonts
    # TODO: test_download_from_url
    # TODO: test_download_from_gdrive
    # TODO: test_create_download_link
    # TODO: test_edit_download_html
    # TODO: test_xy_to_points
    # TODO: test_csv_points_to_shp
    # TODO: test_csv_to_shp
    # TODO: test_csv_to_geojson
    # TODO: test_df_to_geojson
    # TODO: test_csv_to_ee
    # TODO: test_csv_to_gdf
    # TODO: test_csv_to_vector
    # TODO: test_ee_to_geojson
    # TODO: test_ee_to_bbox
    # TODO: test_shp_to_geojson
    # TODO: test_shp_to_ee
    # TODO: test_filter_polygons
    # TODO: test_ee_to_shp
    # TODO: test_ee_to_csv
    # TODO: test_dict_to_csv
    # TODO: test_get_image_thumbnail
    # TODO: test_get_image_collection_thumbnails
    # TODO: test_netcdf_to_ee
    # TODO: test_numpy_to_ee
    # TODO: test_ee_to_numpy
    @unittest.skipUnless(
        importlib.util.find_spec("xee") is not None
        and importlib.util.find_spec("shapely") is not None,
        "xee and shapely are required for ee_to_xarray legacy-grid conversion tests",
    )
    @mock.patch("geemap.common.xr.open_dataset")
    @mock.patch("geemap.common.ee.Initialize")
    @mock.patch("geemap.common.ee.data.is_initialized", return_value=True)
    def test_ee_to_xarray_with_scale_parameter(
        self, mock_is_init, mock_init, mock_open_ds
    ):
        """Test ee_to_xarray with legacy scale parameter (xee v0.0.x API)."""
        # Mock xr.open_dataset to return a dummy dataset
        import xarray as xr

        mock_ds = xr.Dataset()
        mock_open_ds.return_value = mock_ds

        # Call with legacy API parameters
        result = common.ee_to_xarray(
            "ECMWF/ERA5_LAND/HOURLY",
            crs="EPSG:4326",
            scale=0.25,
            n_images=10,
            ee_initialize=False,
        )

        # Verify xr.open_dataset was called
        self.assertTrue(mock_open_ds.called)
        call_args = mock_open_ds.call_args

        # Check that grid params were created (crs_transform, shape_2d in kwargs)
        kwargs = call_args[1]
        # New xee API requires these grid parameters
        self.assertIn("crs_transform", kwargs)
        self.assertIn("shape_2d", kwargs)

        # Verify old params were removed (not passed to xee)
        self.assertNotIn("scale", kwargs)

        # Result should be the mocked dataset (same object)
        self.assertIs(result, mock_ds)

    @mock.patch("geemap.common.xr.open_dataset")
    @mock.patch("geemap.common.ee.Initialize")
    @mock.patch("geemap.common.ee.data.is_initialized", return_value=True)
    @unittest.skipUnless(
        importlib.util.find_spec("xee") is not None
        and importlib.util.find_spec("shapely") is not None,
        "xee and shapely are required for ee_to_xarray legacy-grid conversion tests",
    )
    def test_ee_to_xarray_with_geometry(self, mock_is_init, mock_init, mock_open_ds):
        """Test ee_to_xarray with geometry parameter."""
        import xarray as xr

        mock_ds = xr.Dataset()
        mock_open_ds.return_value = mock_ds

        # Geometry-like object with getInfo(), matching supported inputs.
        class _MockGeometry:

            def getInfo(self):
                return {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-122.5, 37.0],
                            [-121.5, 37.0],
                            [-121.5, 38.0],
                            [-122.5, 38.0],
                            [-122.5, 37.0],
                        ]
                    ],
                }

        mock_geometry = _MockGeometry()

        # Call with geometry
        result = common.ee_to_xarray(
            "LANDSAT/LC09/C02/T1_L2",
            crs="EPSG:32610",
            scale=30,
            geometry=mock_geometry,
            ee_initialize=False,
        )

        # Verify xr.open_dataset was called with grid parameters
        self.assertTrue(mock_open_ds.called)
        call_args = mock_open_ds.call_args
        kwargs = call_args[1]

        # Check grid params exist
        self.assertIn("crs_transform", kwargs)
        self.assertIn("shape_2d", kwargs)

        # Verify old geometry param was removed
        self.assertNotIn("geometry", kwargs)

        # Result should be the mocked dataset
        self.assertIs(result, mock_ds)

    # TODO: test_download_ee_video
    # TODO: test_screen_capture
    # TODO: test_api_docs
    # TODO: test_show_youtube
    # TODO: test_create_colorbar
    # TODO: test_save_colorbar
    def test_minimum_bounding_box(self):
        polygon_coords = [[[-130, 13], [-120, 13], [-120, 32], [-130, 32], [-130, 13]]]
        feature_geojson = {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": polygon_coords},
        }
        bare_geojson = {"type": "Polygon", "coordinates": polygon_coords}

        for geojson in (feature_geojson, bare_geojson):
            with self.subTest(has_geometry="geometry" in geojson):
                self.assertEqual(
                    common.minimum_bounding_box(geojson), ((13, -130), (32, -120))
                )

    # TODO: test_geocode
    def test_is_latlon_valid(self):
        valid_cases = ["40.2, -100.3", "40.2 -100.3", "-90, -180", "90, 180", "0 0"]
        for loc in valid_cases:
            with self.subTest(loc=loc):
                self.assertTrue(common.is_latlon_valid(loc))

        invalid_cases = ["91, 0", "-91, 0", "0, 181", "0, -181", "invalid"]
        for loc in invalid_cases:
            with self.subTest(loc=loc):
                with mock.patch("builtins.print"):
                    self.assertFalse(common.is_latlon_valid(loc))

    def test_latlon_from_text(self):
        valid_cases = [
            ("40.2, -100.3", (40.2, -100.3)),
            ("40.2 -100.3", (40.2, -100.3)),
            ("-90, 180", (-90.0, 180.0)),
        ]
        for loc, expected in valid_cases:
            with self.subTest(loc=loc):
                self.assertEqual(common.latlon_from_text(loc), expected)

        invalid_cases = ["91, 0", "-91, 0", "0, 181", "invalid", "40.2, abc", "40.2,"]
        for loc in invalid_cases:
            with self.subTest(loc=loc):
                with mock.patch("builtins.print"):
                    self.assertIsNone(common.latlon_from_text(loc))

    # TODO: test_search_ee_data
    # TODO: test_ee_data_thumbnail
    # TODO: test_ee_data_html
    @mock.patch.object(common.requests, "get")
    def test_ee_api_to_csv_success(self, mock_get):
        html_content = """
        <div>
          <h2>TestName</h2>
          <br/>
          <p>Test description</p>
          <table class="blue">
            <tr>
              <td><code>TestFunction()</code></td>
              <td>TestReturn</td>
            </tr>
          </table><div class="details">
            <p>Detail 1</p>
            <table>
              <tr>
                <td><code>arg1</code></td>
                <td>Type1</td>
                <td>Desc1</td>
              </tr>
              <tr>
                <td><code>arg2</code></td>
                <td>Type2</td>
                <td>Desc2</td>
              </tr>
            </table>
          </div>
          <h2>TestName2</h2>
          <br/>
          <p>Test description2</p>
          <table class="blue">
            <tr>
              <td><code>TestFunction2()</code></td>
              <td>TestReturn2</td>
            </tr>
          </table><span>not details</span>
        </div>
        """
        mock_response = mock.MagicMock()
        mock_response.content = html_content.encode("utf-8")
        mock_get.return_value = mock_response

        with tempfile.TemporaryDirectory() as temp_dir:
            outfile = os.path.join(temp_dir, "test.csv")
            common.ee_api_to_csv(outfile)

            self.assertTrue(os.path.exists(outfile))
            with open(outfile, "r", encoding="utf-8") as f:
                lines = f.readlines()
                self.assertEqual(len(lines), 3)
                self.assertEqual(
                    lines[0].strip(),
                    "name\tdescription\tfunction\treturns\targument\ttype\tdetails",
                )
                self.assertEqual(
                    lines[1].strip(),
                    "TestName\t\tTestFunction()\tTestReturn\targ1|arg2\tType1|Type2\tDetail 1",
                )
                self.assertEqual(
                    lines[2].strip(), "TestName2\t\tTestFunction2()\tTestReturn2"
                )

    @mock.patch.object(common.requests, "get")
    def test_ee_api_to_csv_default_outfile(self, mock_get):
        mock_response = mock.MagicMock()
        mock_response.content = b"<html></html>"
        mock_get.return_value = mock_response

        with mock.patch("builtins.open", mock.mock_open()) as mock_file:
            common.ee_api_to_csv()
            mock_file.assert_called_once()
            args, _ = mock_file.call_args
            self.assertTrue(args[0].endswith("ee_api_docs.csv"))

    @mock.patch("builtins.print")
    def test_ee_api_to_csv_invalid_ext(self, mock_print):
        common.ee_api_to_csv("test.txt")
        mock_print.assert_called_once_with("The output file must end with .csv")

    @mock.patch("builtins.print")
    @mock.patch.object(common.requests, "get")
    def test_ee_api_to_csv_exception(self, mock_get, mock_print):
        err = Exception("Network error")
        mock_get.side_effect = err

        with tempfile.TemporaryDirectory() as temp_dir:
            outfile = os.path.join(temp_dir, "test.csv")
            common.ee_api_to_csv(outfile)
            mock_print.assert_called_once_with(err)

    # TODO: test_read_api_csv
    # TODO: test_ee_function_tree
    # TODO: test_build_api_tree
    # TODO: test_search_api_tree
    # TODO: test_ee_search
    # TODO: test_ee_user_id
    # TODO: test_build_asset_tree
    # TODO: test_build_repo_tree
    # TODO: test_file_browser
    # TODO: test_date_sequence
    # TODO: test_legend_from_ee
    # TODO: test_vis_to_qml
    # TODO: test_create_nlcd_qml
    # TODO: test_load_GeoTIFF
    # TODO: test_load_GeoTIFFs
    # TODO: test_cog_tile
    # TODO: test_cog_mosaic
    # TODO: test_cog_mosaic_from_file
    # TODO: test_cog_bounds
    # TODO: test_cog_center
    # TODO: test_cog_bands
    # TODO: test_cog_stats
    # TODO: test_cog_info
    # TODO: test_cog_pixel_value
    # TODO: test_stac_tile
    # TODO: test_stac_bounds
    # TODO: test_stac_center
    # TODO: test_stac_bands
    # TODO: test_stac_stats
    # TODO: test_stac_info
    # TODO: test_stac_info_geojson
    # TODO: test_stac_assets
    # TODO: test_stac_pixel_value
    # TODO: test_local_tile_pixel_value
    # TODO: test_local_tile_vmin_vmax
    # TODO: test_local_tile_bands
    def test_bbox_to_geojson(self):
        """Tests bbox_to_geojson."""
        bounds = [-10, -20, 10, 20]
        expected_geojson = {
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [-10, 20],
                        [-10, -20],
                        [10, -20],
                        [10, 20],
                        [-10, 20],
                    ]
                ],
            },
            "type": "Feature",
        }
        self.assertEqual(common.bbox_to_geojson(bounds), expected_geojson)
        self.assertEqual(common.bbox_to_geojson(tuple(bounds)), expected_geojson)

    def test_coords_to_geojson(self):
        """Tests coords_to_geojson."""
        coords = [[-10, -20, 10, 20], [-100, -80, 100, 80]]
        expected_geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [-10, 20],
                                [-10, -20],
                                [10, -20],
                                [10, 20],
                                [-10, 20],
                            ]
                        ],
                    },
                    "type": "Feature",
                },
                {
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [-100, 80],
                                [-100, -80],
                                [100, -80],
                                [100, 80],
                                [-100, 80],
                            ]
                        ],
                    },
                    "type": "Feature",
                },
            ],
        }
        self.assertEqual(common.coords_to_geojson(coords), expected_geojson)

    def test_explode(self):
        """Tests explode."""
        self.assertEqual(list(common.explode([1.0, 2.0])), [[1.0, 2.0]])
        self.assertEqual(
            list(common.explode([[1.0, 2.0], [3.0, 4.0]])), [[1.0, 2.0], [3.0, 4.0]]
        )
        self.assertEqual(
            list(common.explode([[[1.0, 2.0], [3.0, 4.0]]])), [[1.0, 2.0], [3.0, 4.0]]
        )

    def test_get_bounds(self):
        import affine

        self.assertEqual(
            common.get_bounds({"bbox": [-10, 20, 10, 40]}), (-10, 20, 10, 40)
        )

        polygon = {
            "type": "Polygon",
            "coordinates": [[[0, 10], [5, 10], [5, 20], [0, 20], [0, 10]]],
        }
        self.assertEqual(common.get_bounds(polygon), (0, 10, 5, 20))
        self.assertEqual(common.get_bounds(polygon, north_up=False), (0, 20, 5, 10))
        self.assertEqual(
            common.get_bounds({"type": "Feature", "geometry": polygon}), (0, 10, 5, 20)
        )

        point = {"type": "Point", "coordinates": [-5, 30]}
        fc = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": polygon},
                {"type": "Feature", "geometry": point},
            ],
        }
        self.assertEqual(common.get_bounds(fc), (-5, 10, 5, 30))
        self.assertEqual(common.get_bounds(fc, north_up=False), (-5, 30, 5, 10))

        gc = {"type": "GeometryCollection", "geometries": [polygon, point]}
        self.assertEqual(common.get_bounds(gc), (-5, 10, 5, 30))
        self.assertEqual(common.get_bounds(gc, north_up=False), (-5, 30, 5, 10))

        transform = affine.Affine.translation(100, 200) * affine.Affine.scale(2, -3)
        self.assertEqual(
            common.get_bounds(polygon, transform=transform), (100, 170, 110, 140)
        )

        with self.assertRaises(ValueError):
            common.get_bounds({})

    def test_get_center(self):
        polygon = {
            "type": "Polygon",
            "coordinates": [[[-10, 20], [10, 20], [10, 40], [-10, 40], [-10, 20]]],
        }
        self.assertEqual(common.get_center(polygon), (0.0, 30.0))

        fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-2, 4]},
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [6, 12]},
                },
            ],
        }
        self.assertEqual(common.get_center(fc), (2.0, 8.0))

    # TODO: test_image_props
    # TODO: test_image_stats
    def test_adjust_longitude(self):
        cases = [
            (
                {"geometry": {"type": "Point", "coordinates": [-190, 10]}},
                {"geometry": {"type": "Point", "coordinates": [170, 10]}},
            ),
            (
                {"geometry": {"type": "Point", "coordinates": [190, 10]}},
                {"geometry": {"type": "Point", "coordinates": [-170, 10]}},
            ),
            (
                {
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-200, 0], [10, 0], [200, 0]],
                    }
                },
                {
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[160, 0], [10, 0], [-160, 0]],
                    }
                },
            ),
            (
                {
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[-185, 0], [185, 0], [185, 1], [-185, 1]]],
                    }
                },
                {
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[175, 0], [-175, 0], [-175, 1], [175, 1]]],
                    }
                },
            ),
            (
                {"type": "Point", "coordinates": [-210, -5]},
                {"type": "Point", "coordinates": [150, -5]},
            ),
            (
                {"type": "LineString", "coordinates": [[185, 1], [-185, 2]]},
                {"type": "LineString", "coordinates": [[-175, 1], [175, 2]]},
            ),
            (
                {
                    "type": "Polygon",
                    "coordinates": [[[-190, 0], [190, 0], [0, 1], [-190, 0]]],
                },
                {
                    "type": "Polygon",
                    "coordinates": [[[170, 0], [-170, 0], [0, 1], [170, 0]]],
                },
            ),
        ]
        for input_fc, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(common.adjust_longitude(input_fc), expected)

        with mock.patch("builtins.print"):
            self.assertIsNone(common.adjust_longitude(None))

    # TODO: test_zonal_stats
    # TODO: test_zonal_stats_by_group
    # TODO: test_vec_area
    # TODO: test_vec_area_km2
    # TODO: test_vec_area_mi2
    # TODO: test_vec_area_ha
    # TODO: test_remove_geometry
    # TODO: test_image_cell_size
    # TODO: test_image_scale
    # TODO: test_image_band_names
    # TODO: test_image_date
    # TODO: test_image_dates
    # TODO: test_image_area
    # TODO: test_image_area_by_group
    # TODO: test_image_max_value
    # TODO: test_image_min_value
    # TODO: test_image_mean_value
    # TODO: test_image_std_value
    # TODO: test_image_sum_value
    # TODO: test_image_value_list
    # TODO: test_image_histogram
    # TODO: test_image_stats_by_zone
    def _build_grid_ee_fakes(self):
        class FakeNumber:
            def __init__(self, value):
                self.value = value

            def add(self, other):
                other_val = other.value if isinstance(other, FakeNumber) else other
                return self.value + other_val

        class FakeList:
            def __init__(self, items):
                self.items = items

            @staticmethod
            def sequence(start, end, step=1):
                items = []
                current = start
                while current <= end + 1e-12:
                    items.append(current)
                    current += step
                return FakeList(items)

            def map(self, func):
                return FakeList([func(item) for item in self.items])

        class FakeGeometry:
            def __init__(self, bbox=None):
                self.bbox = bbox

            @staticmethod
            def BBox(west, south, east, north):
                return FakeGeometry((west, south, east, north))

            def bounds(self):
                return self

            def coordinates(self):
                west, south, east, north = self.bbox
                coords = [
                    [
                        [west, south],
                        [east, south],
                        [east, north],
                        [west, north],
                        [west, south],
                    ]
                ]
                return mock.Mock(getInfo=lambda: coords)

        class FakeFeature:
            def __init__(self, geometry, properties=None):
                self.geometry_obj = geometry
                self.properties = properties or {}

            def set(self, props):
                self.properties.update(props)
                return self

            def geometry(self):
                return self.geometry_obj

        class FakeFeatureCollection:
            def __init__(self, items):
                if isinstance(items, FakeList):
                    self.features = items.items
                else:
                    self.features = items
                self.filtered_with = None

            def flatten(self):
                flat = []
                for item in self.features:
                    if isinstance(item, FakeFeatureCollection):
                        flat.extend(item.features)
                    else:
                        flat.append(item)
                return FakeFeatureCollection(flat)

            def filterBounds(self, geom):
                filtered = FakeFeatureCollection(self.features)
                filtered.filtered_with = geom
                return filtered

            def geometry(self):
                return self.features[0].geometry()

        return FakeNumber, FakeList, FakeGeometry, FakeFeature, FakeFeatureCollection

    def test_latitude_grid(self):
        FakeNumber, FakeList, FakeGeometry, FakeFeature, FakeFeatureCollection = (
            self._build_grid_ee_fakes()
        )
        with (
            mock.patch.object(ee, "Number", FakeNumber),
            mock.patch.object(ee, "List", FakeList),
            mock.patch.object(ee, "Geometry", FakeGeometry),
            mock.patch.object(ee, "Feature", FakeFeature),
            mock.patch.object(ee, "FeatureCollection", FakeFeatureCollection),
        ):
            grid = common.latitude_grid(step=10, west=-20, east=20, south=-10, north=20)

        self.assertEqual(len(grid.features), 3)
        self.assertEqual(
            [f.properties for f in grid.features],
            [
                {"south": -10, "west": -20, "north": 0, "east": 20},
                {"south": 0, "west": -20, "north": 10, "east": 20},
                {"south": 10, "west": -20, "north": 20, "east": 20},
            ],
        )
        self.assertEqual(
            [f.geometry_obj.bbox for f in grid.features],
            [(-20, -10, 20, 0), (-20, 0, 20, 10), (-20, 10, 20, 20)],
        )

    def test_longitude_grid(self):
        FakeNumber, FakeList, FakeGeometry, FakeFeature, FakeFeatureCollection = (
            self._build_grid_ee_fakes()
        )
        with (
            mock.patch.object(ee, "Number", FakeNumber),
            mock.patch.object(ee, "List", FakeList),
            mock.patch.object(ee, "Geometry", FakeGeometry),
            mock.patch.object(ee, "Feature", FakeFeature),
            mock.patch.object(ee, "FeatureCollection", FakeFeatureCollection),
        ):
            grid = common.longitude_grid(
                step=15, west=-30, east=30, south=-10, north=10
            )

        self.assertEqual(len(grid.features), 4)
        self.assertEqual(
            [f.properties for f in grid.features],
            [
                {"south": -10, "west": -30, "north": 10, "east": -15},
                {"south": -10, "west": -15, "north": 10, "east": 0},
                {"south": -10, "west": 0, "north": 10, "east": 15},
                {"south": -10, "west": 15, "north": 10, "east": 30},
            ],
        )

    def test_latlon_grid(self):
        FakeNumber, FakeList, FakeGeometry, FakeFeature, FakeFeatureCollection = (
            self._build_grid_ee_fakes()
        )
        with (
            mock.patch.object(ee, "Number", FakeNumber),
            mock.patch.object(ee, "List", FakeList),
            mock.patch.object(ee, "Geometry", FakeGeometry),
            mock.patch.object(ee, "Feature", FakeFeature),
            mock.patch.object(ee, "FeatureCollection", FakeFeatureCollection),
        ):
            grid = common.latlon_grid(
                lat_step=10, lon_step=20, west=-20, east=20, south=-10, north=10
            )

        self.assertEqual(len(grid.features), 4)
        self.assertEqual(
            [f.geometry_obj.bbox for f in grid.features],
            [
                (-20, -10, 0, 0),
                (0, -10, 20, 0),
                (-20, 0, 0, 10),
                (0, 0, 20, 10),
            ],
        )

    def test_fishnet(self):
        FakeNumber, FakeList, FakeGeometry, FakeFeature, FakeFeatureCollection = (
            self._build_grid_ee_fakes()
        )
        geom = FakeGeometry((0, 0, 10, 20))
        feature = FakeFeature(geom)
        fc = FakeFeatureCollection([feature])

        with (
            mock.patch.object(ee, "Number", FakeNumber),
            mock.patch.object(ee, "List", FakeList),
            mock.patch.object(ee, "Geometry", FakeGeometry),
            mock.patch.object(ee, "Feature", FakeFeature),
            mock.patch.object(ee, "FeatureCollection", FakeFeatureCollection),
        ):
            result = common.fishnet(geom, rows=2, cols=2, delta=0, intersect=True)
            self.assertEqual(len(result.features), 4)
            self.assertIs(result.filtered_with, geom)

            result_fc = common.fishnet(fc, rows=2, cols=2, delta=0, intersect=False)
            self.assertEqual(len(result_fc.features), 4)
            self.assertIsNone(result_fc.filtered_with)

            with mock.patch.object(common, "ee_export_vector") as mock_export:
                exported = common.fishnet(
                    feature, rows=2, cols=2, delta=0, output="fishnet.shp"
                )
            self.assertIsNone(exported)
            mock_export.assert_called_once()

            with self.assertRaises(ValueError):
                common.fishnet(123)

    # TODO: test_extract_values_to_points
    # TODO: test_extract_timeseries_to_point
    # TODO: test_image_reclassify
    # TODO: test_image_smoothing
    # TODO: test_rename_bands
    # TODO: test_bands_to_image_collection
    # TODO: test_find_landsat_by_path_row
    # TODO: test_str_to_num
    # TODO: test_array_sum
    # TODO: test_array_mean
    # TODO: test_get_annual_NAIP
    # TODO: test_get_all_NAIP
    # TODO: test_annual_NAIP
    # TODO: test_find_NAIP
    # TODO: test_filter_NWI
    # TODO: test_filter_HUC08
    # TODO: test_filter_HUC10
    # TODO: test_find_HUC08
    # TODO: test_find_HUC10
    # TODO: test_find_NWI
    # TODO: test_nwi_add_color
    # TODO: test_nwi_rename
    # TODO: test_summarize_by_group
    # TODO: test_summary_stats
    # TODO: test_column_stats
    # TODO: test_ee_num_round

    def test_num_round(self):
        self.assertEqual(common.num_round(1.2345), 1.23)
        self.assertEqual(common.num_round(1.2345, 3), 1.234)
        self.assertEqual(common.num_round(-1.2, 3), -1.2)

    # TODO: test_png_to_gif
    # TODO: test_jpg_to_gif
    # TODO: test_vector_styling
    # TODO: test_is_GCS
    # TODO: test_kml_to_shp
    # TODO: test_kml_to_geojson
    # TODO: test_kml_to_ee
    # TODO: test_kmz_to_ee
    # TODO: test_csv_to_df
    # TODO: test_ee_to_df
    # TODO: test_shp_to_gdf
    # TODO: test_ee_to_gdf

    def test_delete_shp(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            shp_path = os.path.join(tmpdir, "test.shp")
            extensions = [".shp", ".shx", ".dbf", ".prj"]
            for ext in extensions:
                with open(os.path.join(tmpdir, "test" + ext), "w") as f:
                    f.write("test")

            common.delete_shp(shp_path)

            for ext in extensions:
                self.assertFalse(os.path.exists(os.path.join(tmpdir, "test" + ext)))

    # TODO: test_df_to_ee
    # TODO: test_gdf_to_ee
    # TODO: test_vector_to_geojson
    # TODO: test_vector_to_ee
    # TODO: test_extract_pixel_values

    def test_list_vars(self):
        """Tests list_vars function."""
        common.list_vars_test_int = 1
        common.list_vars_test_str = "test"
        vars_all = common.list_vars()
        vars_int = common.list_vars(var_type=int)
        vars_str = common.list_vars(var_type=str)
        del common.list_vars_test_int
        del common.list_vars_test_str

        self.assertIn("list_vars_test_int", vars_all)
        self.assertIn("list_vars_test_str", vars_all)
        self.assertIn("list_vars_test_int", vars_int)
        self.assertNotIn("list_vars_test_str", vars_int)
        self.assertIn("list_vars_test_str", vars_str)
        self.assertNotIn("list_vars_test_int", vars_str)

    # TODO: test_extract_transect
    # TODO: test_random_sampling
    # TODO: test_osm_to_gdf
    # TODO: test_osm_to_ee
    # TODO: test_osm_to_geojson
    # TODO: test_planet_monthly_tropical
    # TODO: test_planet_biannual_tropical
    # TODO: test_planet_catalog_tropical
    # TODO: test_planet_monthly_tiles_tropical
    # TODO: test_planet_biannual_tiles_tropical
    # TODO: test_planet_tiles_tropical
    # TODO: test_planet_monthly
    # TODO: test_planet_quarterly
    # TODO: test_planet_catalog
    # TODO: test_planet_monthly_tiles
    # TODO: test_planet_quarterly_tiles
    # TODO: test_planet_tiles
    # TODO: test_planet_by_quarter
    # TODO: test_planet_by_month
    # TODO: test_planet_tile_by_quarter
    # TODO: test_planet_tile_by_month
    # TODO: test_get_current_latlon
    # TODO: test_get_census_dict
    # TODO: test_search_xyz_services
    # TODO: test_search_qms
    # TODO: test_get_wms_layers
    # TODO: test_read_file_from_url
    # TODO: test_create_download_button
    # TODO: test_gdf_to_geojson
    # TODO: test_get_temp_dir

    def test_create_contours(self):
        with (
            mock.patch.object(ee.Kernel, "gaussian") as mock_gaussian,
            mock.patch.object(ee.List, "sequence") as mock_sequence,
            mock.patch.object(ee, "ImageCollection") as mock_ic,
            mock.patch.object(ee.Image, "constant") as mock_constant,
        ):
            image = mock.MagicMock(spec=ee.Image)
            region_geom = mock.MagicMock(spec=ee.Geometry)
            region_fc = mock.MagicMock(spec=ee.FeatureCollection)
            kernel = mock.MagicMock()
            constant_img_mock = mock.MagicMock()
            mock_constant.return_value = constant_img_mock
            constant_img_mock.toFloat.return_value = mock.MagicMock()
            mock_gaussian.return_value = kernel

            list_mock = mock.MagicMock()
            list_mock.map.return_value = "contours"
            mock_sequence.return_value = list_mock

            mosaic_mock = mock.MagicMock()
            mosaic_mock.clip.return_value = "clip_geom_result"
            mosaic_mock.clipToCollection.return_value = "clip_fc_result"
            mock_ic.return_value.mosaic.return_value = mosaic_mock

            self.assertEqual(common.create_contours(image, 0.0, 1.0, 0.5), mosaic_mock)
            self.assertEqual(
                common.create_contours(image, 0.0, 1.0, 0.5, region=region_geom),
                "clip_geom_result",
            )
            self.assertEqual(
                common.create_contours(image, 0.0, 1.0, 0.5, region=region_fc),
                "clip_fc_result",
            )

            with self.assertRaisesRegex(TypeError, r"image must be an ee\.Image"):
                common.create_contours("not an image", 0, 1, 0.5)

            message = r"region must be an ee\.Geometry or ee\.FeatureCollection"
            with self.assertRaisesRegex(TypeError, message):
                common.create_contours(image, 0, 1, 0.5, region="not a geometry")

    # TODO: test_get_local_tile_layer
    # TODO: test_get_palettable
    # TODO: test_connect_postgis
    # TODO: test_read_postgis
    # TODO: test_postgis_to_ee
    # TODO: test_points_from_xy
    # TODO: test_vector_centroids
    # TODO: test_bbox_to_gdf

    def test_check_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Test with make_dirs=True.
            dir_path_1 = os.path.join(tmpdir, "subdir1")
            abs_path_1 = common.check_dir(dir_path_1, make_dirs=True)
            self.assertTrue(os.path.exists(abs_path_1))
            self.assertEqual(abs_path_1, os.path.abspath(dir_path_1))

            # Test with make_dirs=False and dir does not exist.
            dir_path_2 = os.path.join(tmpdir, "subdir2")
            with self.assertRaises(FileNotFoundError):
                common.check_dir(dir_path_2, make_dirs=False)

            # Test with make_dirs=False and dir exists.
            os.makedirs(dir_path_2)
            abs_path_2 = common.check_dir(dir_path_2, make_dirs=False)
            self.assertTrue(os.path.exists(abs_path_2))
            self.assertEqual(abs_path_2, os.path.abspath(dir_path_2))

            # Test with invalid type.
            with self.assertRaises(TypeError):
                common.check_dir(123)

    def test_check_file_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Test with make_dirs=True.
            file_path_1 = os.path.join(tmpdir, "subdir1", "file1.txt")
            abs_path_1 = common.check_file_path(file_path_1, make_dirs=True)
            self.assertTrue(os.path.exists(os.path.dirname(abs_path_1)))
            self.assertEqual(abs_path_1, os.path.abspath(file_path_1))

            # Test with make_dirs=False.
            file_path_2 = os.path.join(tmpdir, "subdir2", "file2.txt")
            abs_path_2 = common.check_file_path(file_path_2, make_dirs=False)
            self.assertFalse(os.path.exists(os.path.dirname(abs_path_2)))
            self.assertEqual(abs_path_2, os.path.abspath(file_path_2))

            # Test with home directory character ~.
            file_path_3 = "~/some_dir/file3.txt"
            abs_path_3 = common.check_file_path(file_path_3, make_dirs=False)
            self.assertEqual(
                abs_path_3, os.path.abspath(os.path.expanduser(file_path_3))
            )

            # Test with invalid type.
            with self.assertRaises(TypeError):
                common.check_file_path(123)

    # TODO: test_image_to_cog
    # TODO: test_cog_validate
    # TODO: test_gdf_to_df
    # TODO: test_geojson_to_df
    # TODO: test_ee_join_table
    # TODO: test_gdf_bounds
    # TODO: test_gdf_centroid
    # TODO: test_gdf_geom_type
    # TODO: test_image_to_numpy
    # TODO: test_numpy_to_cog
    # TODO: test_view_lidar
    # TODO: test_read_lidar
    # TODO: test_convert_lidar
    # TODO: test_write_lidar
    # TODO: test_download_folder
    # TODO: test_blend
    # TODO: test_clip_image
    # TODO: test_netcdf_to_tif
    # TODO: test_read_netcdf
    # TODO: test_netcdf_tile_layer
    # TODO: test_classify
    # TODO: test_image_count
    # TODO: test_dynamic_world
    # TODO: test_dynamic_world_s2
    def _make_mock_features(self, count: int, column_values=None):
        """Creates a mock ee.FeatureCollection with deterministic tile geometries."""
        features = mock.MagicMock(spec=ee.FeatureCollection)
        features.size.return_value.getInfo.return_value = count
        if column_values is not None:
            features.aggregate_array.return_value.getInfo.return_value = column_values
        collection = mock.MagicMock()
        collection.get.side_effect = lambda idx: f"raw_feature_{idx}"
        features.toList.return_value = collection
        return features

    def _make_mock_state(
        self,
        *,
        initialized: bool = True,
        credentials=None,
        cloud_api_user_project: str = "test-project",
        cloud_api_base_url: str = ee.data.HIGH_VOLUME_API_BASE_URL,
    ):
        """Creates a mock EEState with explicit attributes."""
        if credentials is None and initialized:
            credentials = object()
        return mock.Mock(
            initialized=initialized,
            credentials=credentials,
            cloud_api_user_project=cloud_api_user_project,
            cloud_api_base_url=cloud_api_base_url,
            cloud_api_resource=None,
            cloud_api_resource_raw=None,
            requests_session=None,
        )

    def test_download_ee_image_tiles_parallel_default_names_and_no_joblib(self):
        """Tests parallel tile download with zero-padded names and no joblib."""
        image = mock.MagicMock(spec=ee.Image)
        features = self._make_mock_features(10)
        state = self._make_mock_state()

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.dict(sys.modules, {"joblib": None, "geedim": None}),
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(common.coreutils, "ee_initialize") as mock_init,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image") as mock_download,
        ):
            common.download_ee_image_tiles_parallel(
                image, features, out_dir=tmpdir, scale=30, extra_opt="value"
            )

            mock_init.assert_not_called()
            self.assertEqual(mock_download.call_count, 10)
            downloaded = {
                call.args[1]: (call.args[2], call.args[5], call.args[9], call.kwargs)
                for call in mock_download.call_args_list
            }
            expected_paths = {
                os.path.join(
                    tmpdir, f"{str(i + 1).zfill(2)}.tif"
                ): f"geom_raw_feature_{i}"
                for i in range(10)
            }
            self.assertEqual(set(downloaded.keys()), set(expected_paths.keys()))
            for path, expected_region in expected_paths.items():
                region, scale, num_threads, kwargs = downloaded[path]
                self.assertEqual(region, expected_region)
                self.assertEqual(scale, 30)
                self.assertEqual(num_threads, 1)
                self.assertEqual(kwargs, {"extra_opt": "value"})

    def test_download_ee_image_tiles_parallel_column_and_prefix(self):
        """Tests column names, sanitization, out_dir containment, and collisions."""
        image = mock.MagicMock(spec=ee.Image)
        features = self._make_mock_features(
            4, column_values=["zone/a", "dir\\b", "2026:01", 42]
        )
        state = self._make_mock_state()

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(os, "getcwd", return_value=tmpdir),
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image") as mock_download,
        ):
            common.download_ee_image_tiles_parallel(
                image, features, out_dir=None, prefix="tile_", column="name"
            )

            features.aggregate_array.assert_called_once_with("name")
            filenames = {call.args[1] for call in mock_download.call_args_list}
            self.assertEqual(
                filenames,
                {
                    os.path.join(tmpdir, "tile_zone_a.tif"),
                    os.path.join(tmpdir, "tile_dir_b.tif"),
                    os.path.join(tmpdir, "tile_2026_01.tif"),
                    os.path.join(tmpdir, "tile_42.tif"),
                },
            )

        colliding_features = self._make_mock_features(2, column_values=["a/b", "a\\b"])
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
        ):
            with self.assertRaisesRegex(ValueError, "Duplicate output filename"):
                common.download_ee_image_tiles_parallel(
                    image, colliding_features, out_dir=tmpdir, column="name"
                )

        case_features = self._make_mock_features(2, column_values=["TileA", "tilea"])
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(os.path, "normcase", side_effect=str.lower),
        ):
            with self.assertRaisesRegex(ValueError, "Duplicate output filename"):
                common.download_ee_image_tiles_parallel(
                    image, case_features, out_dir=tmpdir, column="name"
                )

        escaping_features = self._make_mock_features(1, column_values=["tile"])
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
        ):
            out_sub = os.path.join(tmpdir, "foo")
            with self.assertRaisesRegex(ValueError, "escapes output directory"):
                common.download_ee_image_tiles_parallel(
                    image,
                    escaping_features,
                    out_dir=out_sub,
                    prefix="../foo_bar/",
                    column="name",
                )
            with self.assertRaisesRegex(ValueError, "null byte"):
                common.download_ee_image_tiles_parallel(
                    image,
                    escaping_features,
                    out_dir=out_sub,
                    prefix="bad\x00",
                    column="name",
                )

        null_name_features = self._make_mock_features(1, column_values=["bad\x00tile"])
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
        ):
            with self.assertRaisesRegex(ValueError, "null byte"):
                common.download_ee_image_tiles_parallel(
                    image, null_name_features, out_dir=tmpdir, column="name"
                )

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                os.path, "commonpath", side_effect=ValueError("different drives")
            ),
        ):
            with self.assertRaisesRegex(ValueError, "escapes output directory"):
                common.download_ee_image_tiles_parallel(
                    image, escaping_features, out_dir=tmpdir, column="name"
                )

        if hasattr(os, "symlink"):
            with (
                self.subTest("symlinks"),
                tempfile.TemporaryDirectory() as tmpdir,
                mock.patch.object(common.ee.data, "_get_state", return_value=state),
            ):
                out_sub = os.path.join(tmpdir, "tiles")
                os.makedirs(out_sub)
                outside = os.path.join(tmpdir, "outside.tif")
                try:
                    os.symlink(outside, os.path.join(out_sub, "escape.tif"))
                except (OSError, NotImplementedError) as exc:
                    self.skipTest(f"Symlinks unavailable: {exc}")
                sym_escape = self._make_mock_features(1, column_values=["escape"])
                with self.assertRaisesRegex(ValueError, "escapes output directory"):
                    common.download_ee_image_tiles_parallel(
                        image, sym_escape, out_dir=out_sub, column="name"
                    )
                target = os.path.join(out_sub, "a.tif")
                os.symlink(target, os.path.join(out_sub, "b.tif"))
                sym_dup = self._make_mock_features(2, column_values=["a", "b"])
                with self.assertRaisesRegex(ValueError, "Duplicate output filename"):
                    common.download_ee_image_tiles_parallel(
                        image, sym_dup, out_dir=out_sub, column="name"
                    )

        bad_col_features = self._make_mock_features(2, column_values=["only_one"])
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
        ):
            with self.assertRaisesRegex(ValueError, "Could not retrieve column"):
                common.download_ee_image_tiles_parallel(
                    image, bad_col_features, out_dir=tmpdir, column="name"
                )

    def test_download_ee_image_tiles_parallel_initializes_once_on_main_thread(self):
        """Tests uninitialized and API-key EE session initialization behavior."""
        image = mock.MagicMock(spec=ee.Image)
        features = self._make_mock_features(3)
        state = self._make_mock_state(
            initialized=False,
            credentials=None,
            cloud_api_user_project="earthengine-legacy",
        )
        call_order = []

        def record_init(**kwargs):
            self.assertIs(threading.current_thread(), threading.main_thread())
            call_order.append(("init", kwargs))

        features.size.side_effect = lambda: (
            call_order.append(("size", None))
            or mock.Mock(getInfo=mock.Mock(return_value=3))
        )

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                common.coreutils, "ee_initialize", side_effect=record_init
            ) as mock_init,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image"),
        ):
            common.download_ee_image_tiles_parallel(
                image, features, out_dir=tmpdir, ee_init=True, project_id="my-project"
            )

            mock_init.assert_called_once_with(
                opt_url=ee.data.HIGH_VOLUME_API_BASE_URL,
                project="my-project",
            )
            self.assertEqual(
                call_order,
                [
                    (
                        "init",
                        {
                            "opt_url": ee.data.HIGH_VOLUME_API_BASE_URL,
                            "project": "my-project",
                        },
                    ),
                    ("size", None),
                ],
            )

        api_key_state = mock.Mock(
            initialized=True,
            credentials=None,
            cloud_api_user_project="test-project",
            cloud_api_base_url=ee.data.HIGH_VOLUME_API_BASE_URL,
            cloud_api_resource=None,
            cloud_api_resource_raw=None,
            requests_session=None,
        )
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(
                common.ee.data, "_get_state", return_value=api_key_state
            ),
            mock.patch.object(common.coreutils, "ee_initialize") as mock_init,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image"),
        ):
            common.download_ee_image_tiles_parallel(
                image, features, out_dir=tmpdir, ee_init=True
            )
            mock_init.assert_not_called()

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(common.coreutils, "ee_initialize") as mock_init,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image"),
        ):
            common.download_ee_image_tiles_parallel(
                image, features, out_dir=tmpdir, ee_init=False
            )
            mock_init.assert_not_called()

    def test_download_ee_image_tiles_parallel_session_warnings_and_refresh(self):
        """Tests high-volume and project_id warnings plus main-thread cred refresh."""
        image = mock.MagicMock(spec=ee.Image)
        features = self._make_mock_features(2)
        default_url_state = self._make_mock_state(
            cloud_api_user_project="existing-proj",
            cloud_api_base_url="https://earthengine.googleapis.com",
        )

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(
                common.ee.data, "_get_state", return_value=default_url_state
            ),
            mock.patch.object(common.coreutils, "ee_initialize") as mock_init,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image"),
        ):
            with warnings.catch_warnings(record=True) as caught_no_proj:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir
                )
            mock_init.assert_not_called()
            hv_warnings = [
                str(w.message)
                for w in caught_no_proj
                if issubclass(w.category, UserWarning)
            ]
            self.assertEqual(len(hv_warnings), 1)
            self.assertIn("high-volume endpoint", hv_warnings[0])

            with warnings.catch_warnings(record=True) as caught_mismatch:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir, project_id="other-proj"
                )
            mismatch_warnings = [
                str(w.message)
                for w in caught_mismatch
                if issubclass(w.category, UserWarning)
            ]
            self.assertEqual(len(mismatch_warnings), 2)
            self.assertIn("existing-proj", mismatch_warnings[1])
            self.assertIn("other-proj", mismatch_warnings[1])

        import gc
        import weakref
        import google.auth.transport.requests

        real_request_cls = google.auth.transport.requests.Request
        received_requests = []

        class _FakeCreds:
            valid = False

            def refresh(self, request):
                received_requests.append(request)

        raw_creds = _FakeCreds()
        hv_state = self._make_mock_state(
            cloud_api_user_project="existing-proj",
            cloud_api_base_url=ee.data.HIGH_VOLUME_API_BASE_URL,
        )
        hv_state.requests_session = mock.Mock()
        hv_state.cloud_api_resource_raw = mock.Mock(
            _http=mock.Mock(credentials=raw_creds)
        )
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=hv_state),
            mock.patch.object(
                google.auth.transport.requests, "Request", wraps=real_request_cls
            ) as mock_request_cls,
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image"),
        ):
            with warnings.catch_warnings(record=True) as caught_ok:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir, project_id="existing-proj"
                )
            mock_request_cls.assert_called_once_with()
            self.assertEqual(len(received_requests), 1)
            self.assertIsInstance(received_requests[0], real_request_cls)
            req_ref = weakref.ref(received_requests[0])
            received_requests.clear()
            gc.collect()
            self.assertIsNone(req_ref())
            self.assertEqual(
                [w for w in caught_ok if issubclass(w.category, UserWarning)], []
            )
            hv_state.requests_session.close.assert_not_called()

    def test_download_ee_image_tiles_parallel_max_workers_and_job_args(self):
        """Tests max_workers defaults, overrides, num_threads, and job_args."""
        image = mock.MagicMock(spec=ee.Image)
        features_10 = self._make_mock_features(10)
        features_2 = self._make_mock_features(2)
        features_1 = self._make_mock_features(1)
        state = self._make_mock_state()
        real_executor = concurrent.futures.ThreadPoolExecutor
        observed_max_workers = []

        def spy_executor(*args, **kwargs):
            observed_max_workers.append(kwargs.get("max_workers"))
            return real_executor(*args, **kwargs)

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image") as mock_download,
            mock.patch.object(
                concurrent.futures, "ThreadPoolExecutor", side_effect=spy_executor
            ),
        ):
            with warnings.catch_warnings(record=True) as caught_default:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image, features_10, out_dir=tmpdir
                )
            self.assertEqual(
                [
                    w
                    for w in caught_default
                    if issubclass(w.category, DeprecationWarning)
                ],
                [],
            )

            common.download_ee_image_tiles_parallel(
                image, features_2, out_dir=tmpdir
            )
            common.download_ee_image_tiles_parallel(
                image, features_1, out_dir=tmpdir, num_threads=None
            )
            self.assertIsNone(mock_download.call_args_list[-1].args[9])

            with warnings.catch_warnings(record=True) as caught_precedence:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image,
                    features_10,
                    out_dir=tmpdir,
                    max_workers=2,
                    job_args={"n_jobs": 5},
                    num_threads=3,
                )
            self.assertTrue(
                any(
                    issubclass(w.category, DeprecationWarning)
                    for w in caught_precedence
                )
            )
            self.assertEqual(mock_download.call_args_list[-1].args[9], 3)

            with warnings.catch_warnings(record=True) as caught_legacy:
                warnings.simplefilter("always")
                common.download_ee_image_tiles_parallel(
                    image, features_10, out_dir=tmpdir, job_args={"n_jobs": 3}
                )
                common.download_ee_image_tiles_parallel(
                    image, features_10, out_dir=tmpdir, job_args={"n_jobs": -1}
                )
                common.download_ee_image_tiles_parallel(
                    image, features_10, out_dir=tmpdir, job_args={"n_jobs": True}
                )
                common.download_ee_image_tiles_parallel(
                    image, features_10, out_dir=tmpdir, job_args={}
                )
            self.assertEqual(
                len(
                    [
                        w
                        for w in caught_legacy
                        if issubclass(w.category, DeprecationWarning)
                    ]
                ),
                4,
            )

            self.assertEqual(observed_max_workers, [4, 2, 1, 2, 3, 4, 4, 4])

        for bad_workers in (0, -1, True, 1.5):
            bad_val: object = bad_workers
            with self.assertRaises(ValueError):
                common.download_ee_image_tiles_parallel(
                    image,
                    features_10,
                    max_workers=bad_val,  # pyrefly: ignore[bad-argument-type]
                )
        bad_job_args: object = "bad"
        with self.assertRaises(TypeError):
            common.download_ee_image_tiles_parallel(
                image,
                features_10,
                job_args=bad_job_args,  # pyrefly: ignore[bad-argument-type]
            )

    def test_download_ee_image_tiles_parallel_errors_and_empty(self):
        """Tests input validation, empty collections, and future cancellation."""
        image = mock.MagicMock(spec=ee.Image)
        with self.assertRaises(ValueError):
            common.download_ee_image_tiles_parallel(image, "not_a_feature_collection")

        empty_features = self._make_mock_features(0)
        state = self._make_mock_state()
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(common, "download_ee_image") as mock_download,
        ):
            common.download_ee_image_tiles_parallel(
                image, empty_features, out_dir=tmpdir
            )
            empty_features.toList.assert_not_called()
            mock_download.assert_not_called()

        failing_features = self._make_mock_features(3)
        queued_future = mock.Mock()
        failing_future = mock.Mock()
        failing_future.result.side_effect = RuntimeError("tile failed")
        fake_executor = mock.MagicMock()
        fake_executor.__enter__.return_value = fake_executor
        fake_executor.submit.side_effect = [
            failing_future,
            queued_future,
            queued_future,
        ]

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                concurrent.futures,
                "ThreadPoolExecutor",
                return_value=fake_executor,
            ),
            mock.patch.object(
                concurrent.futures,
                "as_completed",
                return_value=[failing_future],
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "tile failed"):
                common.download_ee_image_tiles_parallel(
                    image, failing_features, out_dir=tmpdir, max_workers=2
                )
            self.assertEqual(queued_future.cancel.call_count, 2)

        submitted_future = mock.Mock()
        submit_fail_executor = mock.MagicMock()
        submit_fail_executor.__enter__.return_value = submit_fail_executor
        submit_fail_executor.submit.side_effect = [
            submitted_future,
            RuntimeError("submit failed"),
        ]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                concurrent.futures,
                "ThreadPoolExecutor",
                return_value=submit_fail_executor,
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "submit failed"):
                common.download_ee_image_tiles_parallel(
                    image, failing_features, out_dir=tmpdir, max_workers=2
                )
            submitted_future.cancel.assert_called_once()

    def test_download_ee_image_tiles_parallel_geedim_concurrency(self):
        """Tests max_requests (modern geedim) and num_threads (legacy geedim)."""
        image = mock.MagicMock(spec=ee.Image)
        features = self._make_mock_features(2)
        state = self._make_mock_state()

        class _ModernBaseImage:

            def download(self, filename, overwrite=False, max_requests=32):
                pass

        class _LegacyBaseImage:

            def download(self, filename, overwrite=False, num_threads=None):
                pass

        modern_geedim = mock.Mock(download=mock.Mock(BaseImage=_ModernBaseImage))
        legacy_geedim = mock.Mock(download=mock.Mock(BaseImage=_LegacyBaseImage))
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.object(common.ee.data, "_get_state", return_value=state),
            mock.patch.object(
                common.ee,
                "Feature",
                side_effect=lambda raw: mock.Mock(
                    geometry=mock.Mock(return_value=f"geom_{raw}")
                ),
            ),
            mock.patch.object(common, "download_ee_image") as mock_download,
        ):
            with mock.patch.dict(sys.modules, {"geedim": modern_geedim}):
                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir
                )
                self.assertIsNone(mock_download.call_args_list[-1].args[9])
                self.assertEqual(
                    mock_download.call_args_list[-1].kwargs, {"max_requests": 1}
                )

                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir, max_requests=5
                )
                self.assertEqual(
                    mock_download.call_args_list[-1].kwargs, {"max_requests": 5}
                )

            with mock.patch.dict(sys.modules, {"geedim": legacy_geedim}):
                common.download_ee_image_tiles_parallel(
                    image, features, out_dir=tmpdir
                )
                self.assertEqual(mock_download.call_args_list[-1].args[9], 1)
                self.assertEqual(mock_download.call_args_list[-1].kwargs, {})

    def test_download_ee_image_tiles_parallel_overlapping_credential_lock(self):
        """Tests refcounted credential refresh locking across overlapping calls."""

        class _FakeCreds:
            valid = True

            def refresh(self, request):
                return request

        creds = _FakeCreds()
        state = self._make_mock_state(credentials=creds)
        with common._lock_ee_credential_refresh(state):
            wrapper_a = creds.refresh
            self.assertIsNot(wrapper_a, _FakeCreds.refresh.__get__(creds, _FakeCreds))
            with common._lock_ee_credential_refresh(state):
                self.assertIs(creds.refresh, wrapper_a)
            self.assertIs(creds.refresh, wrapper_a)
        self.assertNotIn("refresh", creds.__dict__)
        self.assertEqual(common._ACTIVE_CREDENTIAL_REFRESH_PATCHES, {})

    # TODO: test_download_ee_image_collection

    def test_get_palette_colors(self):
        # Test with n_class.
        colors = common.get_palette_colors("viridis", n_class=5)
        self.assertEqual(len(colors), 5)
        self.assertTrue(all(isinstance(c, str) and len(c) == 6 for c in colors))
        self.assertEqual(colors, ["440154", "3b528b", "21918c", "5ec962", "fde725"])

        # Test with hashtag=True.
        colors_hashtag = common.get_palette_colors("viridis", 5, hashtag=True)
        self.assertTrue(all(c.startswith("#") for c in colors_hashtag))
        self.assertEqual(
            colors_hashtag, ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"]
        )

        # Test with no n_class (should default to a reasonable number, e.g., 256 for continuous).
        colors_default = common.get_palette_colors("viridis")
        self.assertGreater(len(colors_default), 1)
        self.assertTrue(all(isinstance(c, str) and len(c) == 6 for c in colors_default))

        # Test invalid cmap name.
        with self.assertRaises(ValueError):
            common.get_palette_colors("invalid_cmap_name")

    # TODO: test_plot_raster
    # TODO: test_plot_raster_3d

    @mock.patch("geemap.common.IFrame")
    @mock.patch("geemap.common.display")
    def test_display_html(self, mock_display, mock_iframe):
        mock_iframe.return_value = "iframe_object"
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as fp:
            html_file = fp.name
        try:
            common.display_html(html_file, width=800, height=400)
            mock_iframe.assert_called_once_with(src=html_file, width=800, height=400)
            mock_display.assert_called_once_with(mock_iframe.return_value)
        finally:
            os.remove(html_file)

        with self.assertRaisesRegex(ValueError, "is not a valid file path"):
            common.display_html("non_existent_file.html")

    # TODO: test_bbox_coords
    # TODO: test_requireJS
    # TODO: test_setupJS
    # TODO: test_change_require
    # TODO: test_ee_vector_style

    @mock.patch("geemap.common.requests.head")
    def test_get_direct_url(self, mock_head):
        mock_response = mock.Mock()
        mock_response.url = "https://example.com/direct_url"
        mock_head.return_value = mock_response

        # Test with a URL that redirects.
        self.assertEqual(
            common.get_direct_url("https://example.com/redirect"),
            "https://example.com/direct_url",
        )
        mock_head.assert_called_with(
            "https://example.com/redirect", allow_redirects=True
        )

        # Test with a direct URL.
        self.assertEqual(
            common.get_direct_url("https://example.com/direct_url"),
            "https://example.com/direct_url",
        )
        mock_head.assert_called_with(
            "https://example.com/direct_url", allow_redirects=True
        )

        # Test with non-http URL.
        with self.assertRaisesRegex(ValueError, "url must start with http."):
            common.get_direct_url("ftp://example.com/file")

        # Test with non-string URL.
        with self.assertRaisesRegex(ValueError, "url must be a string."):
            common.get_direct_url(123)

    # TODO: test_add_crs
    # TODO: test_jrc_hist_monthly_history
    # TODO: test_html_to_streamlit
    # TODO: test_image_convolution
    # TODO: test_download_ned
    # TODO: test_mosaic
    # TODO: test_reproject
    # TODO: test_download_3dep_lidar
    # TODO: test_create_legend
    # TODO: test_is_arcpy
    # TODO: test_arc_active_map
    # TODO: test_arc_active_view
    # TODO: test_arc_add_layer
    # TODO: test_arc_zoom_to_extent
    # TODO: test_get_current_year

    def test_html_to_gradio(self):
        html_list = [
            "<!DOCTYPE html>",
            "<html>",
            "<body>",
            "    <script>",
            '        L.tileLayer("url", {',
            '            "attribution": "..."',
            "        }).addTo(map);",
            '       function(e) { console.log("foo"); }',
            '       "should be kept";',
            "    </script>",
            "</body>",
            "</html>",
        ]
        gradio_html = common.html_to_gradio(html_list, width="800px", height="400px")
        self.assertIn('<iframe style="width: 800px; height: 400px"', gradio_html)
        self.assertNotIn('function(e) { console.log("foo"); }', gradio_html)
        self.assertIn('"should be kept";', gradio_html)

    # TODO: test_image_check
    # TODO: test_image_client
    # TODO: test_image_center
    # TODO: test_image_bounds
    # TODO: test_image_metadata
    # TODO: test_image_bandcount
    # TODO: test_image_size
    # TODO: test_image_projection
    # TODO: test_image_set_crs
    # TODO: test_image_geotransform
    # TODO: test_image_resolution

    def test_find_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dir_path = pathlib.Path(tmpdir)
            f1 = dir_path / "file1.txt"
            f2 = dir_path / "file2.csv"
            f1.touch()
            f2.touch()
            subdir = dir_path / "subdir"
            subdir.mkdir()
            f3 = subdir / "file3.txt"
            f4 = subdir / "file4.py"
            f3.touch()
            f4.touch()

            # Test recursive search, full path, no extension.
            result = common.find_files(tmpdir, fullpath=True, recursive=True)
            expected = [str(f1), str(f2), str(f3), str(f4)]
            self.assertCountEqual(result, expected)

            # Test recursive search, full path, with extension "txt".
            result = common.find_files(
                tmpdir, ext=".txt", fullpath=True, recursive=True
            )
            expected = [str(f1), str(f3)]
            self.assertCountEqual(result, expected)

            result = common.find_files(tmpdir, ext="txt", fullpath=True, recursive=True)
            expected = [str(f1), str(f3)]
            self.assertCountEqual(result, expected)

            # Test non-recursive search, full path, with extension "txt".
            result = common.find_files(
                tmpdir, ext="txt", fullpath=True, recursive=False
            )
            expected = [str(f1)]
            self.assertCountEqual(result, expected)

            # Test recursive search, no full path, with extension "txt".
            result = common.find_files(
                tmpdir, ext="txt", fullpath=False, recursive=True
            )
            expected = ["file1.txt", "file3.txt"]
            self.assertCountEqual(result, expected)

            # Test non-recursive search, no full path, no extension.
            result = common.find_files(tmpdir, fullpath=False, recursive=False)
            expected = ["file1.txt", "file2.csv"]
            self.assertCountEqual(result, expected)

    def test_zoom_level_resolution(self):
        self.assertAlmostEqual(
            common.zoom_level_resolution(zoom=0, latitude=0), 156543.04, places=4
        )
        self.assertAlmostEqual(
            common.zoom_level_resolution(zoom=10, latitude=0), 152.8740625, places=4
        )
        self.assertAlmostEqual(
            common.zoom_level_resolution(zoom=10, latitude=math.pi / 3),
            76.43703125,
            places=4,
        )
        self.assertAlmostEqual(
            common.zoom_level_resolution(zoom=10, latitude=-math.pi / 3),
            76.43703125,
            places=4,
        )

    def test_lnglat_to_meters(self):
        x, y = common.lnglat_to_meters(longitude=0, latitude=0)
        self.assertAlmostEqual(x, 0)
        self.assertAlmostEqual(y, 0)

        x, y = common.lnglat_to_meters(longitude=1, latitude=2)
        self.assertAlmostEqual(x, 111319.4908, places=4)
        self.assertAlmostEqual(y, 222684.2085, places=4)

        x, y = common.lnglat_to_meters(10, 20)
        lng, lat = common.meters_to_lnglat(x, y)
        self.assertAlmostEqual(lng, 10, places=4)
        self.assertAlmostEqual(lat, 20, places=4)

    def test_meters_to_lnglat(self):
        lng, lat = common.meters_to_lnglat(x=0, y=0)
        self.assertAlmostEqual(lng, 0)
        self.assertAlmostEqual(lat, 0)

        lng, lat = common.meters_to_lnglat(x=111319.4908, y=222684.2085)
        self.assertAlmostEqual(lng, 1.0, places=4)
        self.assertAlmostEqual(lat, 2.0, places=4)

        x, y = common.lnglat_to_meters(10, 20)
        lng, lat = common.meters_to_lnglat(x, y)
        self.assertAlmostEqual(lng, 10, places=4)
        self.assertAlmostEqual(lat, 20, places=4)

    def test_bounds_to_xy_range(self):
        expected = (
            common.lnglat_to_meters(-10, -20)[0],
            common.lnglat_to_meters(10, 20)[0],
        ), (
            common.lnglat_to_meters(-10, -20)[1],
            common.lnglat_to_meters(10, 20)[1],
        )
        self.assertEqual(common.bounds_to_xy_range([-10, -20, 10, 20]), expected)
        self.assertEqual(common.bounds_to_xy_range((-10, -20, 10, 20)), expected)
        self.assertEqual(common.bounds_to_xy_range([(-20, -10), (20, 10)]), expected)

        with self.assertRaises(ValueError):
            common.bounds_to_xy_range([1, 2, 3])
        with self.assertRaises(TypeError):
            common.bounds_to_xy_range("invalid")

    def test_center_zoom_to_xy_range(self):
        x_range, y_range = common.center_zoom_to_xy_range(center=(0, 0), zoom=2)
        self.assertAlmostEqual(x_range[0], -19926188.8520, places=4)
        self.assertAlmostEqual(x_range[1], 19926188.8520, places=4)
        self.assertAlmostEqual(y_range[0], -11068715.6594, places=4)
        self.assertAlmostEqual(y_range[1], 11068715.6594, places=4)

        x_range, y_range = common.center_zoom_to_xy_range(center=(0, 0), zoom=3)
        self.assertAlmostEqual(x_range[0], -9963094.4260, places=4)
        self.assertAlmostEqual(x_range[1], 9963094.4260, places=4)
        self.assertAlmostEqual(y_range[0], -4163881.1441, places=4)
        self.assertAlmostEqual(y_range[1], 4163881.1441, places=4)

    def test_get_geometry_coords(self):
        from shapely.geometry import LineString, MultiPolygon, Point, Polygon

        poly = MultiPolygon([Polygon([(0, 1), (2, 1), (2, 3), (0, 3), (0, 1)])])
        line = LineString([(1, 2), (3, 4)])
        pt = Point(5, 6)

        self.assertEqual(
            common.get_geometry_coords({"geom": poly}, "geom", "x", "Polygon"),
            [0.0, 2.0, 2.0, 0.0, 0.0],
        )
        self.assertEqual(
            common.get_geometry_coords({"geom": poly}, "geom", "y", "MultiPolygon"),
            [1.0, 1.0, 3.0, 3.0, 1.0],
        )
        self.assertEqual(
            common.get_geometry_coords({"geom": line}, "geom", "x", "LineString"),
            [1.0, 3.0],
        )
        self.assertEqual(
            common.get_geometry_coords({"geom": line}, "geom", "y", "LineString"),
            [2.0, 4.0],
        )
        self.assertEqual(
            common.get_geometry_coords({"geom": pt}, "geom", "x", "Point"), 5.0
        )
        self.assertEqual(
            common.get_geometry_coords({"geom": pt}, "geom", "y", "Point"), 6.0
        )

        self.assertAlmostEqual(
            common.get_geometry_coords(
                {"geom": pt}, "geom", "x", "Point", mercator=True
            ),
            common.lnglat_to_meters(5.0, 0)[0],
        )
        self.assertAlmostEqual(
            common.get_geometry_coords(
                {"geom": pt}, "geom", "y", "Point", mercator=True
            ),
            common.lnglat_to_meters(0, 6.0)[1],
        )

    def test_landsat_scaling(self):
        image = mock.MagicMock(spec=ee.Image)
        optical_bands_mock = mock.MagicMock(name="optical_bands_mock")
        thermal_bands_mock = mock.MagicMock(name="thermal_bands_mock")
        qa_pixel_mock = mock.MagicMock(name="qa_pixel_mock")

        def select_side_effect(band_selector):
            if band_selector == "SR_B.":
                return optical_bands_mock
            if band_selector == "ST_B.*":
                return thermal_bands_mock
            if band_selector == "QA_PIXEL":
                return qa_pixel_mock

            raise ValueError(f"Unexpected band selector: {band_selector}")

        image.select.side_effect = select_side_effect

        scaled_optical = mock.MagicMock(name="scaled_optical")
        optical_bands_mock.multiply.return_value.add.return_value = scaled_optical

        scaled_thermal = mock.MagicMock(name="scaled_thermal")
        thermal_bands_mock.multiply.return_value.add.return_value = scaled_thermal

        qa_mask = mock.MagicMock(name="qa_mask")
        qa_pixel_mock.bitwiseAnd.return_value.eq.return_value = qa_mask

        # To allow chaining addBands().addBands().updateMask().
        image.addBands.return_value = image

        # Test case 1: thermal_bands=True, apply_fmask=False.
        image.reset_mock()
        optical_bands_mock.reset_mock()
        thermal_bands_mock.reset_mock()
        qa_pixel_mock.reset_mock()
        common.landsat_scaling(image, thermal_bands=True, apply_fmask=False)
        image.select.assert_has_calls([mock.call("SR_B."), mock.call("ST_B.*")])
        self.assertEqual(image.select.call_count, 2)
        optical_bands_mock.multiply.assert_called_with(0.0000275)
        optical_bands_mock.multiply().add.assert_called_with(-0.2)
        thermal_bands_mock.multiply.assert_called_with(0.00341802)
        thermal_bands_mock.multiply().add.assert_called_with(149)
        image.addBands.assert_has_calls(
            [
                mock.call(scaled_thermal, None, True),
                mock.call(scaled_optical, None, True),
            ]
        )
        image.updateMask.assert_not_called()

        # Test case 2: thermal_bands=False, apply_fmask=False.
        image.reset_mock()
        optical_bands_mock.reset_mock()
        thermal_bands_mock.reset_mock()
        qa_pixel_mock.reset_mock()
        common.landsat_scaling(image, thermal_bands=False, apply_fmask=False)
        image.select.assert_called_once_with("SR_B.")
        optical_bands_mock.multiply.assert_called_with(0.0000275)
        optical_bands_mock.multiply().add.assert_called_with(-0.2)
        thermal_bands_mock.multiply.assert_not_called()
        image.addBands.assert_called_once_with(scaled_optical, None, True)
        image.updateMask.assert_not_called()

        # Test case 3: thermal_bands=True, apply_fmask=True.
        image.reset_mock()
        optical_bands_mock.reset_mock()
        thermal_bands_mock.reset_mock()
        qa_pixel_mock.reset_mock()
        common.landsat_scaling(image, thermal_bands=True, apply_fmask=True)
        image.select.assert_has_calls(
            [mock.call("SR_B."), mock.call("ST_B.*"), mock.call("QA_PIXEL")],
            any_order=True,
        )
        self.assertEqual(image.select.call_count, 3)
        optical_bands_mock.multiply.assert_called_with(0.0000275)
        optical_bands_mock.multiply().add.assert_called_with(-0.2)
        thermal_bands_mock.multiply.assert_called_with(0.00341802)
        thermal_bands_mock.multiply().add.assert_called_with(149)
        qa_pixel_mock.bitwiseAnd.assert_called_once_with(31)
        qa_pixel_mock.bitwiseAnd().eq.assert_called_once_with(0)
        image.addBands.assert_has_calls(
            [
                mock.call(scaled_thermal, None, True),
                mock.call(scaled_optical, None, True),
            ]
        )
        image.updateMask.assert_called_once_with(qa_mask)

        # Test case 4: thermal_bands=False, apply_fmask=True.
        image.reset_mock()
        optical_bands_mock.reset_mock()
        thermal_bands_mock.reset_mock()
        qa_pixel_mock.reset_mock()
        common.landsat_scaling(image, thermal_bands=False, apply_fmask=True)
        image.select.assert_has_calls(
            [mock.call("SR_B."), mock.call("QA_PIXEL")], any_order=True
        )
        self.assertEqual(image.select.call_count, 2)
        optical_bands_mock.multiply.assert_called_with(0.0000275)
        optical_bands_mock.multiply().add.assert_called_with(-0.2)
        thermal_bands_mock.multiply.assert_not_called()
        qa_pixel_mock.bitwiseAnd.assert_called_once_with(31)
        qa_pixel_mock.bitwiseAnd().eq.assert_called_once_with(0)
        image.addBands.assert_called_once_with(scaled_optical, None, True)
        image.updateMask.assert_called_once_with(qa_mask)

    # TODO: test_tms_to_geotiff
    # TODO: test_tif_to_jp2
    # TODO: test_ee_to_geotiff
    def test_create_grid(self):
        mock_geom = mock.MagicMock(spec=ee.Geometry)
        mock_proj = mock.Mock(name="proj")
        mock_geom.projection.return_value = mock_proj
        mock_geom.coveringGrid.return_value = "grid-result"

        self.assertEqual(common.create_grid(mock_geom, 1000), "grid-result")
        mock_geom.coveringGrid.assert_called_once_with(mock_proj, 1000)

        mock_fc = mock.MagicMock(spec=ee.FeatureCollection)
        mock_fc.geometry.return_value = mock_geom
        mock_geom.coveringGrid.reset_mock()
        self.assertEqual(
            common.create_grid(mock_fc, 500, proj="EPSG:3857"), "grid-result"
        )
        mock_geom.coveringGrid.assert_called_once_with("EPSG:3857", 500)

        mock_img = mock.MagicMock(spec=ee.Image)
        mock_img.geometry.return_value = mock_geom
        mock_geom.coveringGrid.reset_mock()
        self.assertEqual(
            common.create_grid(mock_img, 250, proj="EPSG:4326"), "grid-result"
        )
        mock_geom.coveringGrid.assert_called_once_with("EPSG:4326", 250)

        with self.assertRaises(ValueError):
            common.create_grid("invalid", 100)

    def test_jslink_slider_label(self):
        int_slider = ipywidgets.IntSlider(value=5)
        int_label = ipywidgets.Label(value="0")
        common.jslink_slider_label(int_slider, int_label)
        int_slider.value = 10
        self.assertEqual(int_label.value, "10")

        float_slider = ipywidgets.FloatSlider(value=5.5)
        float_label = ipywidgets.Label(value="0.0")
        common.jslink_slider_label(float_slider, float_label)
        float_slider.value = 10.1
        self.assertEqual(float_label.value, "10.1")

    def test_check_basemap(self):
        self.assertEqual(common.check_basemap("ROADMAP"), "Google Maps")
        self.assertEqual(common.check_basemap("SATELLITE"), "Google Satellite")
        self.assertEqual(common.check_basemap("TERRAIN"), "Google Terrain")
        self.assertEqual(common.check_basemap("HYBRID"), "Google Hybrid")
        self.assertEqual(common.check_basemap("roadmap"), "Google Maps")
        self.assertEqual(common.check_basemap("satellite"), "Google Satellite")
        self.assertEqual(common.check_basemap("terrain"), "Google Terrain")
        self.assertEqual(common.check_basemap("hybrid"), "Google Hybrid")
        self.assertEqual(common.check_basemap("OpenStreetMap"), "OpenStreetMap")

        self.assertIsNone(common.check_basemap(None))
        self.assertEqual(common.check_basemap(123), 123)

    @mock.patch.object(os.path, "exists")
    @mock.patch.object(
        builtins,
        "open",
        new_callable=mock.mock_open,
        read_data='{"access_token": "TOKEN"}',
    )
    def test_get_ee_token_exists(self, mock_file, mock_exists):
        del mock_file  # Unused.
        mock_exists.return_value = True
        token = common.get_ee_token()
        self.assertEqual(token, {"access_token": "TOKEN"})

    @mock.patch.object(os.path, "exists")
    @mock.patch.object(sys, "stdout", new_callable=io.StringIO)
    def test_get_ee_token_not_exists(self, mock_stdout, mock_exists):
        mock_exists.return_value = False
        token = common.get_ee_token()
        self.assertIsNone(token)
        self.assertIn("credentials not found", mock_stdout.getvalue())

    # TODO: test_geotiff_to_image
    # TODO: test_xee_to_image
    # TODO: test_array_to_memory_file
    # TODO: test_array_to_image

    @mock.patch.object(psutil, "Process")
    def test_is_studio_lab(self, mock_process):
        mock_process.return_value.parent.return_value.cmdline.return_value = [
            "python",
            "/path/to/studiolab/bin/jupyter",
        ]
        self.assertTrue(common.is_studio_lab())

        mock_process.return_value.parent.return_value.cmdline.return_value = [
            "python",
            "/home/user/run.py",
        ]
        self.assertFalse(common.is_studio_lab())

    @mock.patch.object(psutil, "Process")
    def test_is_on_aws(self, mock_process):
        mock_process.return_value.parent.return_value.cmdline.return_value = [
            "python",
            "/home/ec2-user/run.py",
        ]
        self.assertTrue(common.is_on_aws())

        mock_process.return_value.parent.return_value.cmdline.return_value = [
            "python",
            "script.aws",
        ]
        self.assertTrue(common.is_on_aws())

        mock_process.return_value.parent.return_value.cmdline.return_value = [
            "python",
            "/home/user/run.py",
        ]
        self.assertFalse(common.is_on_aws())

    # TODO: test_xarray_to_raster

    def test_hex_to_rgba(self):
        self.assertEqual(common.hex_to_rgba("#000000", 1.0), "rgba(0,0,0,1.0)")
        self.assertEqual(common.hex_to_rgba("000000", 1.0), "rgba(0,0,0,1.0)")
        self.assertEqual(common.hex_to_rgba("#FF0000", 0.5), "rgba(255,0,0,0.5)")
        self.assertEqual(common.hex_to_rgba("00FF00", 0.0), "rgba(0,255,0,0.0)")
        self.assertEqual(common.hex_to_rgba("0000FF", 1.0), "rgba(0,0,255,1.0)")
        self.assertEqual(common.hex_to_rgba("#FFFFFF", 0.7), "rgba(255,255,255,0.7)")

    def test_replace_top_level_hyphens(self):
        self.assertEqual(
            common.replace_top_level_hyphens({"a-b": 1, "c": 2}), {"a_b": 1, "c": 2}
        )
        self.assertEqual(
            common.replace_top_level_hyphens({"a-b": {"c-d": 1}}),
            {"a_b": {"c-d": 1}},
        )
        self.assertEqual(
            common.replace_top_level_hyphens([{"a-b": 1}, {"c-d": 2}]),
            [{"a-b": 1}, {"c-d": 2}],
        )
        self.assertEqual(common.replace_top_level_hyphens(1), 1)
        self.assertEqual(common.replace_top_level_hyphens("test"), "test")
        self.assertEqual(common.replace_top_level_hyphens({"a_b": 1}), {"a_b": 1})

    def test_replace_hyphens_in_keys(self):
        self.assertEqual(
            common.replace_hyphens_in_keys({"a-b": 1, "c": 2}), {"a_b": 1, "c": 2}
        )
        self.assertEqual(
            common.replace_hyphens_in_keys({"a-b": {"c-d": 1}}), {"a_b": {"c_d": 1}}
        )
        self.assertEqual(
            common.replace_hyphens_in_keys([{"a-b": 1}, {"c-d": 2}]),
            [{"a_b": 1}, {"c_d": 2}],
        )
        self.assertEqual(common.replace_hyphens_in_keys(1), 1)
        self.assertEqual(common.replace_hyphens_in_keys("test"), "test")
        self.assertEqual(common.replace_hyphens_in_keys({"a_b": 1}), {"a_b": 1})

    def test_remove_port_from_string(self):
        self.assertEqual(
            common.remove_port_from_string("http://127.0.0.1:8080"),
            "http://127.0.0.1",
        )
        self.assertEqual(
            common.remove_port_from_string("http://127.0.0.1"), "http://127.0.0.1"
        )
        self.assertEqual(
            common.remove_port_from_string("https://127.0.0.1:8080"),
            "https://127.0.0.1:8080",
        )
        self.assertEqual(
            common.remove_port_from_string("ABCD http://10.0.0.1:1234 EFGH"),
            "ABCD http://10.0.0.1 EFGH",
        )
        self.assertEqual(common.remove_port_from_string("no url"), "no url")
        self.assertEqual(
            common.remove_port_from_string('{"url": "http://127.0.0.1:8000/tile"}'),
            '{"url": "http://127.0.0.1/tile"}',
        )

    # TODO: test_pmtiles_metadata

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        style = common.pmtiles_style("some_url")
        self.assertIn("layers", style)
        self.assertEqual(6, len(style["layers"]))

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style_cmap_list(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        style = common.pmtiles_style("some_url", cmap=["#1a9850", "#91cf60"])
        self.assertEqual(style["layers"][0]["paint"]["circle-color"], "#1a9850")
        self.assertEqual(style["layers"][1]["paint"]["line-color"], "#1a9850")
        self.assertEqual(style["layers"][2]["paint"]["fill-color"], "#1a9850")
        self.assertEqual(style["layers"][3]["paint"]["circle-color"], "#91cf60")
        self.assertEqual(style["layers"][4]["paint"]["line-color"], "#91cf60")
        self.assertEqual(style["layers"][5]["paint"]["fill-color"], "#91cf60")

    @mock.patch.object(common, "pmtiles_metadata")
    @mock.patch.object(colormaps, "get_palette")
    def test_pmtiles_style_cmap_palette(self, mock_get_palette, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        mock_get_palette.return_value = ["440154", "414287"]
        style = common.pmtiles_style("some_url", cmap="viridis")
        self.assertEqual(style["layers"][0]["paint"]["circle-color"], "#440154")
        self.assertEqual(style["layers"][1]["paint"]["line-color"], "#440154")
        self.assertEqual(style["layers"][2]["paint"]["fill-color"], "#440154")
        self.assertEqual(style["layers"][3]["paint"]["circle-color"], "#414287")
        self.assertEqual(style["layers"][4]["paint"]["line-color"], "#414287")
        self.assertEqual(style["layers"][5]["paint"]["fill-color"], "#414287")

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style_layers_str(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        style = common.pmtiles_style("some_url", layers="layer1")
        self.assertEqual(3, len(style["layers"]))
        self.assertEqual(style["layers"][0]["id"], "layer1_point")

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style_layers_list(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        style = common.pmtiles_style("some_url", layers=["layer2"])
        self.assertEqual(3, len(style["layers"]))
        self.assertEqual(style["layers"][0]["id"], "layer2_point")

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style_layers_invalid_list(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        with self.assertRaises(ValueError):
            common.pmtiles_style("some_url", layers=["layer1", "invalid_layer"])

    @mock.patch.object(common, "pmtiles_metadata")
    def test_pmtiles_style_layers_invalid_type(self, mock_pmtiles_metadata):
        mock_pmtiles_metadata.return_value = {
            "layer_names": ["layer1", "layer2"],
            "center": [0, 0, 0],
            "bounds": [0, 0, 0, 0],
        }
        with self.assertRaises(ValueError):
            common.pmtiles_style(
                "some_url", layers=123
            )

    def test_check_html_string(self):
        with tempfile.TemporaryDirectory() as root_dir:
            root = pathlib.Path(root_dir)

            # Create a dummy image file.
            temp_file = root / "test_image.png"
            img = Image.new("RGB", (1, 1), color="red")
            img.save(temp_file)

            img_data = temp_file.read_bytes()
            base64_data = base64.b64encode(img_data).decode("utf-8")
            expected_base64_src = f"data:image/png;base64,{base64_data}"

            html_string = f'<html><body><img src="{temp_file}"></body></html>'

            result_html = common.check_html_string(html_string)

            self.assertIn(expected_base64_src, result_html)
            self.assertNotIn(str(temp_file), result_html)


if __name__ == "__main__":
    unittest.main()
