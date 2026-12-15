import unittest
from unittest.mock import Mock

from dbt_platform_tooling.setup_snowflake_dev import configure


class DeveloperEnvironmentTests(unittest.TestCase):
    def test_existing_process_and_user_values_are_reused(self):
        read = Mock(return_value="JK")
        write = Mock()
        prompt = Mock()
        configure({"DBT_SNOWFLAKE_USER": "developer@example.com"}, read, write, prompt)
        read.assert_called_once_with("DBT_DEV_SUFFIX")
        write.assert_not_called()
        prompt.assert_not_called()

    def test_missing_values_are_saved(self):
        write = Mock()
        configure({}, Mock(return_value=None), write, Mock(side_effect=["developer@example.com", "JK"]))
        self.assertEqual(
            write.call_args_list,
            [
                unittest.mock.call("DBT_SNOWFLAKE_USER", "developer@example.com"),
                unittest.mock.call("DBT_DEV_SUFFIX", "JK"),
            ],
        )

    def test_missing_suffix_reprompts_on_invalid_input(self):
        write = Mock()
        prompt = Mock(side_effect=["", "John-Smith", "JOHN_SMITH"])
        configure({"DBT_SNOWFLAKE_USER": "developer@example.com"}, Mock(return_value=None), write, prompt)
        write.assert_called_once_with("DBT_DEV_SUFFIX", "JOHN_SMITH")
        self.assertEqual(prompt.call_count, 3)

    def test_invalid_existing_suffix_fails_with_explanation(self):
        with self.assertRaisesRegex(ValueError, "DBT_DEV_SUFFIX"):
            configure({"DBT_DEV_SUFFIX": "invalid-suffix", "DBT_SNOWFLAKE_USER": "user"}, Mock(), Mock())
