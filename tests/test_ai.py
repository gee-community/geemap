"""Tests for the ai module."""

import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

try:
    from google import genai  # noqa: F401
    from google.genai import errors, types

    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False
    errors = None
    types = None

try:
    import ipywidgets
    import numpy as np
    from PIL import Image

    HAS_IMAGE_LIBS = True
except ImportError:
    HAS_IMAGE_LIBS = False
    ipywidgets = None
    np = None
    Image = None


class FakeMap(ipywidgets.VBox if ipywidgets is not None else object):
    """A widget stand-in for geemap.Map used by Genie layout code."""

    def __init__(self, *args, **kwargs):
        if ipywidgets is not None:
            super().__init__()
        self.ee_layer_dict = {}
        self.layers = [mock.Mock(), mock.Mock()]
        self.zoom = 1

    def add(self, *args, **kwargs):
        return None

    def set_center(self, *args, **kwargs):
        return None

    def addLayer(self, *args, **kwargs):
        return None

    def clear(self):
        return None

    def layer_to_image(self, *args, **kwargs):
        return None

    def get_scale(self):
        return 1000


def _make_response(text="ok", finish_reason=None, parts=None):
    """Builds a lightweight generate_content response double."""
    response = mock.Mock()
    response.text = text
    candidate = mock.Mock()
    if finish_reason is None and types is not None:
        finish_reason = types.FinishReason.STOP
    candidate.finish_reason = finish_reason
    response.candidates = [candidate]
    if parts is None:
        parts = [mock.Mock()] if text else []
    response.parts = parts
    return response


def _client_error(code, message="error"):
    return errors.ClientError(
        code, {"error": {"message": message, "code": code, "status": "ERROR"}}
    )


def _server_error(code, message="error"):
    return errors.ServerError(
        code, {"error": {"message": message, "code": code, "status": "ERROR"}}
    )


@unittest.skipIf(not HAS_GENAI, "google-genai is not installed")
class TestAIModule(unittest.TestCase):
    """Tests for geemap.ai helpers and public APIs."""

    @classmethod
    def setUpClass(cls):
        from geemap import ai

        cls.ai = ai

    def test_module_import(self):
        """Verifies geemap.ai imports and exposes the public classes."""
        self.assertTrue(hasattr(self.ai, "Genie"))
        self.assertTrue(hasattr(self.ai, "DatasetExplorer"))
        self.assertTrue(callable(self.ai.is_valid_question))
        self.assertTrue(callable(self.ai.fix_ee_python_code))
        self.assertTrue(callable(self.ai.explain_relevance_from_stac_json))
        self.assertTrue(hasattr(self.ai, "genai"))
        self.assertFalse(hasattr(self.ai, "glm"))

    def test_genie_requires_project_and_api_key(self):
        """Verifies Genie validates project ID and Google API key."""
        with mock.patch.object(self.ai.coreutils, "get_env_var", return_value=None):
            with self.assertRaises(ValueError) as project_error:
                self.ai.Genie(initialize_ee=False)
            self.assertIn("project ID", str(project_error.exception))

            with self.assertRaises(ValueError) as key_error:
                self.ai.Genie(project="demo-project", initialize_ee=False)
            self.assertIn("Google API key", str(key_error.exception))

    def test_dataset_explorer_requires_project(self):
        """Verifies DatasetExplorer validates the Google Cloud project ID."""
        with mock.patch.object(self.ai.coreutils, "get_env_var", return_value=None):
            with self.assertRaises(ValueError) as error:
                self.ai.DatasetExplorer()
            self.assertIn("Google Cloud project ID", str(error.exception))

    @mock.patch.object(genai, "Client")
    def test_colab_secret_resolution_via_get_env_var(self, mock_client_cls):
        """Verifies standalone functions resolve GOOGLE_API_KEY through get_env_var."""
        mock_client = mock_client_cls.return_value
        mock_client.models.generate_content.return_value = _make_response("True")

        def fake_get_env_var(key):
            if key == "GOOGLE_API_KEY":
                return "colab-secret-key"
            return None

        with mock.patch.object(
            self.ai.coreutils, "get_env_var", side_effect=fake_get_env_var
        ) as mock_get_env_var:
            result = self.ai.is_valid_question("global forest cover")

        self.assertTrue(result)
        mock_get_env_var.assert_any_call("GOOGLE_API_KEY")
        mock_client_cls.assert_called_with(api_key="colab-secret-key")

    @mock.patch.object(genai, "Client")
    def test_generate_content_and_stream(self, mock_client_cls):
        """Verifies non-streaming and streaming content generation."""
        mock_client = mock_client_cls.return_value
        mock_client.models.generate_content.return_value = _make_response(
            "This dataset is relevant."
        )
        stream = iter([_make_response("chunk-1"), _make_response("chunk-2")])
        mock_client.models.generate_content_stream.return_value = stream

        with mock.patch.object(
            self.ai.coreutils, "get_env_var", return_value="test-key"
        ):
            text = self.ai.explain_relevance_from_stac_json(
                "forest change", {"id": "COPERNICUS/S2"}, stream=False
            )
            streamed = self.ai.explain_relevance_from_stac_json(
                "forest change", {"id": "COPERNICUS/S2"}, stream=True
            )

        self.assertEqual(text, "This dataset is relevant.")
        self.assertIs(streamed, stream)
        mock_client.models.generate_content.assert_called()
        mock_client.models.generate_content_stream.assert_called()
        generate_kwargs = mock_client.models.generate_content.call_args.kwargs
        self.assertEqual(generate_kwargs["model"], "gemini-3-pro-preview")
        self.assertIn("forest change", generate_kwargs["contents"])

    @mock.patch.object(genai, "Client")
    def test_is_valid_question(self, mock_client_cls):
        """Verifies is_valid_question treats only a False reply as invalid."""
        mock_client = mock_client_cls.return_value

        with mock.patch.object(
            self.ai.coreutils, "get_env_var", return_value="test-key"
        ):
            mock_client.models.generate_content.return_value = _make_response("False")
            self.assertFalse(self.ai.is_valid_question("hello"))

            mock_client.models.generate_content.return_value = _make_response(" true ")
            self.assertTrue(self.ai.is_valid_question("rainfall in Iowa"))

            mock_client.models.generate_content.return_value = _make_response("maybe")
            self.assertTrue(self.ai.is_valid_question("cheese futures"))

    def test_fix_ee_python_code_valid_json(self):
        """Verifies fix_ee_python_code applies a valid JSON correction."""
        mock_client = mock.Mock()
        mock_client.models.generate_content.return_value = _make_response(
            json.dumps(
                {
                    "code": "ee.Image('USGS/SRTMGL1_003')",
                    "thoughts": "Replaced an invalid dataset id.",
                }
            )
        )
        run_results = [Exception("bad code"), None]

        def fake_run(code, ee_module, geemap_instance):
            result = run_results.pop(0)
            if isinstance(result, Exception):
                raise result

        with (
            mock.patch.object(
                self.ai, "_create_genai_client", return_value=mock_client
            ),
            mock.patch.object(self.ai, "run_ee_code", side_effect=fake_run),
        ):
            fixed = self.ai.fix_ee_python_code(
                "ee.Image('bad')", mock.Mock(), mock.Mock()
            )

        self.assertEqual(fixed, "ee.Image('USGS/SRTMGL1_003')")
        config = mock_client.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(config["response_mime_type"], "application/json")
        self.assertIs(config["response_schema"], self.ai.CodeThoughts)

    def test_fix_ee_python_code_invalid_json_retries(self):
        """Verifies invalid JSON responses are retried until parsing succeeds."""
        mock_client = mock.Mock()
        mock_client.models.generate_content.side_effect = [
            _make_response("not-json"),
            _make_response(
                json.dumps(
                    {
                        "code": "ee.Image('USGS/SRTMGL1_003')",
                        "thoughts": "Used a valid image id.",
                    }
                )
            ),
        ]
        run_results = [Exception("syntax error"), None]

        def fake_run(code, ee_module, geemap_instance):
            result = run_results.pop(0)
            if isinstance(result, Exception):
                raise result

        with (
            mock.patch.object(
                self.ai, "_create_genai_client", return_value=mock_client
            ),
            mock.patch.object(self.ai, "run_ee_code", side_effect=fake_run),
        ):
            fixed = self.ai.fix_ee_python_code(
                "ee.Image('bad'", mock.Mock(), mock.Mock()
            )

        self.assertEqual(fixed, "ee.Image('USGS/SRTMGL1_003')")
        self.assertEqual(mock_client.models.generate_content.call_count, 2)

    def test_fix_ee_python_code_exhausts_retries(self):
        """Verifies fix_ee_python_code raises after repeated execution failures."""
        mock_client = mock.Mock()
        mock_client.models.generate_content.return_value = _make_response(
            json.dumps({"code": "ee.Image('still-bad')", "thoughts": "Tried again."})
        )

        with (
            mock.patch.object(
                self.ai, "_create_genai_client", return_value=mock_client
            ),
            mock.patch.object(
                self.ai, "run_ee_code", side_effect=Exception("still failing")
            ),
        ):
            with self.assertRaises(Exception) as error:
                self.ai.fix_ee_python_code("ee.Image('bad')", mock.Mock(), mock.Mock())

        self.assertIn("still failing", str(error.exception))
        self.assertEqual(mock_client.models.generate_content.call_count, 5)

    def test_date_handling_logic(self):
        """Verifies interval and datetime matching helpers."""
        start = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
        end = datetime.datetime(2020, 12, 31, tzinfo=datetime.timezone.utc)
        collection = (start, end)

        self.assertTrue(
            self.ai.matches_datetime(
                collection, datetime.datetime(2020, 6, 1, tzinfo=datetime.timezone.utc)
            )
        )
        self.assertFalse(
            self.ai.matches_datetime(
                collection, datetime.datetime(2019, 6, 1, tzinfo=datetime.timezone.utc)
            )
        )
        self.assertTrue(
            self.ai.matches_interval(
                collection,
                (
                    datetime.datetime(2020, 6, 1, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 7, 1, tzinfo=datetime.timezone.utc),
                ),
            )
        )
        self.assertFalse(
            self.ai.matches_interval(
                collection,
                (
                    datetime.datetime(2021, 1, 1, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2021, 2, 1, tzinfo=datetime.timezone.utc),
                ),
            )
        )

        open_ended = (start, None)
        self.assertTrue(
            self.ai.matches_datetime(
                open_ended,
                datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone.utc),
            )
        )


@unittest.skipIf(not HAS_GENAI, "google-genai is not installed")
class TestGenie(unittest.TestCase):
    """Tests for Genie chat, retries, recitation, and image analysis."""

    @classmethod
    def setUpClass(cls):
        from geemap import ai

        cls.ai = ai

    def setUp(self):
        self.client = mock.Mock()
        self.chat_proxy = mock.Mock()
        self.client.chats.create.return_value = self.chat_proxy
        self.captured_tools = []

        def capture_chat(*args, **kwargs):
            config = kwargs.get("config") or {}
            tools = config.get("tools") or []
            if tools:
                self.captured_tools = tools
            return self.chat_proxy

        self.client.chats.create.side_effect = capture_chat

        self.map_instance = FakeMap()

        patchers = [
            mock.patch.object(self.ai.genai, "Client", return_value=self.client),
            mock.patch.object(self.ai.storage, "Client"),
            mock.patch.object(self.ai.requests, "get"),
            mock.patch.object(self.ai.geemap, "Map", return_value=self.map_instance),
            mock.patch.object(self.ai.coreutils, "ee_initialize"),
            mock.patch.object(self.ai.time, "sleep"),
            mock.patch.object(
                self.ai.coreutils,
                "get_env_var",
                side_effect=lambda key: {
                    "EE_PROJECT_ID": "demo-project",
                    "GOOGLE_PROJECT_ID": "demo-project",
                    "GOOGLE_API_KEY": "colab-secret-key",
                }.get(key),
            ),
        ]
        self.mocks = [patcher.start() for patcher in patchers]
        for patcher in patchers:
            self.addCleanup(patcher.stop)

        storage_client = self.mocks[1].return_value
        storage_client.get_bucket.return_value = mock.Mock()
        self.mocks[2].return_value.content = b"logo-bytes"

    def _make_genie(self, **kwargs):
        defaults = {
            "project": "demo-project",
            "google_api_key": "explicit-key",
            "initialize_ee": False,
        }
        defaults.update(kwargs)
        return self.ai.Genie(**defaults)

    def _submit(self, genie, command):
        command_input = genie.children[1]
        command_input.value = command
        for callback in command_input._submission_callbacks.callbacks:
            callback(command_input)

    def test_genie_resolves_colab_api_key(self):
        """Verifies Genie reads GOOGLE_API_KEY through get_env_var."""
        self._make_genie(google_api_key=None)
        self.ai.genai.Client.assert_called_with(api_key="colab-secret-key")

    def test_genie_chat_with_tools(self):
        """Verifies Genie creates a chat session with callable tools."""
        self.chat_proxy.send_message.return_value = _make_response("Displayed DEM.")
        genie = self._make_genie()
        self._submit(genie, "show Australia DEM")

        self.assertTrue(self.captured_tools)
        tool_names = [tool.__name__ for tool in self.captured_tools]
        self.assertIn("set_center", tool_names)
        self.assertIn("show_layer", tool_names)
        self.assertIn("analyze_image", tool_names)
        create_kwargs = self.client.chats.create.call_args_list[0].kwargs
        self.assertEqual(create_kwargs["model"], "gemini-1.5-flash")
        self.assertIn("system_instruction", create_kwargs["config"])
        self.assertEqual(
            create_kwargs["config"]["automatic_function_calling"], {"disable": False}
        )
        send_kwargs = self.chat_proxy.send_message.call_args.kwargs
        self.assertEqual(send_kwargs["message"], "show Australia DEM")
        self.assertEqual(send_kwargs["config"]["temperature"], 0)
        self.assertEqual(send_kwargs["config"]["max_output_tokens"], 5000)

    def test_genie_recitation_handling(self):
        """Verifies recitation finish reasons trigger a rephrased retry."""
        recitation = _make_response(
            text=None,
            finish_reason=types.FinishReason.RECITATION,
            parts=[],
        )
        success = _make_response("Rephrased answer.")
        self.chat_proxy.send_message.side_effect = [recitation, success]

        genie = self._make_genie()
        self._submit(genie, "repeat a copyrighted passage")

        self.assertEqual(self.chat_proxy.send_message.call_count, 2)
        second_message = self.chat_proxy.send_message.call_args_list[1].kwargs[
            "message"
        ]
        self.assertIn("RECITATION", second_message)
        self.assertIn("Rephrase the answer", second_message)

    def test_genie_retries_429_and_503(self):
        """Verifies Genie retries HTTP 429 and 503 errors."""
        self.chat_proxy.send_message.side_effect = [
            _client_error(429, "quota"),
            _server_error(503, "unavailable"),
            _make_response("Recovered."),
        ]
        genie = self._make_genie()
        self._submit(genie, "show a watershed")

        self.assertEqual(self.chat_proxy.send_message.call_count, 3)
        self.ai.time.sleep.assert_called()

    def test_genie_does_not_retry_other_client_errors(self):
        """Verifies non-retryable client errors are raised."""
        self.chat_proxy.send_message.side_effect = _client_error(400, "bad request")
        genie = self._make_genie()
        with self.assertRaises(errors.ClientError) as error:
            self._submit(genie, "show a watershed")
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.chat_proxy.send_message.call_count, 1)

    @unittest.skipIf(not HAS_IMAGE_LIBS, "Pillow or numpy is not installed")
    def test_pil_image_analysis(self):
        """Verifies analyze_image sends a PIL image through generate_content."""
        genie = self._make_genie()
        self.assertTrue(self.captured_tools)
        analyze_image = next(
            tool for tool in self.captured_tools if tool.__name__ == "analyze_image"
        )

        image = Image.new("RGB", (4, 4), color=(10, 20, 30))
        pixels = np.array(image)
        pixels[0, 0] = (200, 10, 10)
        image = Image.fromarray(pixels)

        layer = {"ee_layer": mock.Mock(name="SRTM")}
        layer["ee_layer"].name = "SRTM"
        self.map_instance.ee_layer_dict = {"SRTM": layer}
        self.client.models.generate_content.return_value = _make_response(
            "A varied terrain tile."
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            image_path = os.path.join(tmpdir, "tile.jpg")
            image.save(image_path)
            with (
                mock.patch.object(
                    self.ai.coreutils, "temp_file_path", return_value=image_path
                ),
                mock.patch.object(self.ai.PIL.Image, "open", return_value=image),
            ):
                result = analyze_image()

        self.assertEqual(result, "A varied terrain tile.")
        generate_kwargs = self.client.models.generate_content.call_args.kwargs
        self.assertEqual(generate_kwargs["model"], "gemini-1.5-flash")
        contents = generate_kwargs["contents"]
        self.assertEqual(len(contents), 2)
        self.assertIsInstance(contents[0], str)
        self.assertIs(contents[1], image)
        genie.map_dirty = False


if __name__ == "__main__":
    unittest.main()
