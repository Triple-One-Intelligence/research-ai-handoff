# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import MagicMock, patch

import pytest

import app.repositories.driver as driver


class TestValidateIndex:
    def test_valid_simple_name(self):
        driver.validate_index("ValueFulltextIndex")

    def test_valid_with_underscores(self):
        driver.validate_index("my_index_1")

    def test_rejects_spaces(self):
        with pytest.raises(ValueError, match="Invalid index name"):
            driver.validate_index("bad index")

    def test_rejects_special_chars(self):
        with pytest.raises(ValueError, match="Invalid index name"):
            driver.validate_index("index; DROP INDEX")

    def test_rejects_empty(self):
        with pytest.raises(ValueError, match="Invalid index name"):
            driver.validate_index("")

    def test_rejects_starts_with_number(self):
        with pytest.raises(ValueError, match="Invalid index name"):
            driver.validate_index("1index")


class TestGetDriver:
    def test_raises_when_not_initialized(self):
        original = driver._driver
        try:
            driver._driver = None
            with pytest.raises(RuntimeError, match="Neo4j driver not initialized"):
                driver.get_driver()
        finally:
            driver._driver = original

    def test_returns_driver_when_initialized(self):
        mock_driver = MagicMock()
        original = driver._driver
        try:
            driver._driver = mock_driver
            assert driver.get_driver() is mock_driver
        finally:
            driver._driver = original


class TestShutdown:
    def test_closes_driver_and_sets_none(self):
        mock_driver = MagicMock()
        original = driver._driver
        try:
            driver._driver = mock_driver
            driver.shutdown()
            mock_driver.close.assert_called_once()
            assert driver._driver is None
        finally:
            driver._driver = original

    def test_noop_when_no_driver(self):
        original = driver._driver
        try:
            driver._driver = None
            driver.shutdown()  # should not raise
            assert driver._driver is None
        finally:
            driver._driver = original


class TestConnectToDatabase:
    @patch("app.repositories.driver.GraphDatabase")
    def test_connects_successfully(self, mock_gdb):
        mock_driver = MagicMock()
        mock_gdb.driver.return_value = mock_driver
        original = driver._driver
        try:
            driver.connect_to_database(max_retries=1)
            mock_driver.verify_connectivity.assert_called_once()
            assert driver._driver is mock_driver
        finally:
            driver._driver = original

    @patch("app.repositories.driver.time.sleep")
    @patch("app.repositories.driver.GraphDatabase")
    def test_retries_on_failure(self, mock_gdb, mock_sleep):
        mock_driver = MagicMock()
        mock_gdb.driver.return_value = mock_driver
        mock_driver.verify_connectivity.side_effect = [
            ConnectionError("down"),
            None,  # succeeds on retry
        ]
        original = driver._driver
        try:
            driver.connect_to_database(max_retries=2, retry_delay=0.1)
            assert mock_driver.verify_connectivity.call_count == 2
            assert driver._driver is mock_driver
        finally:
            driver._driver = original

    @patch("app.repositories.driver.time.sleep")
    @patch("app.repositories.driver.GraphDatabase")
    def test_raises_after_max_retries(self, mock_gdb, mock_sleep):
        mock_driver = MagicMock()
        mock_gdb.driver.return_value = mock_driver
        mock_driver.verify_connectivity.side_effect = ConnectionError("down")
        original = driver._driver
        try:
            with pytest.raises(ConnectionError, match="down"):
                driver.connect_to_database(max_retries=2, retry_delay=0.01)
        finally:
            driver._driver = original


class TestStartup:
    @patch("app.repositories.driver.ensure_vector_index")
    @patch("app.repositories.driver.ensure_fulltext_indexes")
    @patch("app.repositories.driver.ensure_property_indexes")
    @patch("app.repositories.driver.connect_to_database")
    def test_connects_and_ensures_indexes(
        self,
        mock_connect,
        mock_ensure_prop,
        mock_ensure_full,
        mock_ensure_vector,
    ):
        mock_driver = MagicMock()
        original = driver._driver
        try:

            def set_driver():
                driver._driver = mock_driver

            mock_connect.side_effect = lambda: set_driver()

            driver.startup()

            mock_connect.assert_called_once()
            mock_ensure_prop.assert_called_once_with(mock_driver)
            mock_ensure_full.assert_called_once_with(mock_driver)
            mock_ensure_vector.assert_called_once_with(mock_driver, driver.settings.EMBED_DIMENSIONS)
        finally:
            driver._driver = original

    @patch("app.repositories.driver.connect_to_database")
    def test_raises_and_closes_driver_on_failure(self, mock_connect):
        mock_driver = MagicMock()
        original = driver._driver
        try:
            driver._driver = mock_driver
            mock_connect.side_effect = ConnectionError("down")

            with pytest.raises(ConnectionError, match="down"):
                driver.startup()

            mock_driver.close.assert_called_once()
        finally:
            driver._driver = original

    @patch("app.repositories.driver.connect_to_database")
    def test_raises_without_close_when_driver_is_none(self, mock_connect):
        original = driver._driver
        try:
            driver._driver = None
            mock_connect.side_effect = ConnectionError("down")

            with pytest.raises(ConnectionError, match="down"):
                driver.startup()

            assert driver._driver is None
        finally:
            driver._driver = original


class TestEnsureFulltextIndexes:
    def test_ensure_fulltext_indexes_is_idempotent(self):
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

        driver.ensure_fulltext_indexes(mock_driver)

        calls = mock_session.run.call_args_list
        # Should still be idempotent: three CREATE IF NOT EXISTS (person_name,
        # org_name, output_text) + await all indexes
        assert len(calls) == 4
        for call in calls[:3]:
            assert "CREATE FULLTEXT INDEX" in call[0][0]
            assert "IF NOT EXISTS" in call[0][0]
        assert calls[3][0][0] == "CALL db.awaitIndexes()"


class TestValidatePropertyName:
    def test_valid_property_name(self):
        driver.validate_property_name("value")

    def test_rejects_invalid_property_name(self):
        with pytest.raises(ValueError, match="Invalid property name"):
            driver.validate_property_name("name; DROP INDEX")


class TestEnsurePropertyIndexes:
    def test_creates_all_indexes_and_awaits_once(self):
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

        driver.ensure_property_indexes(mock_driver)

        calls = mock_session.run.call_args_list
        index_count = len(driver._PROPERTY_INDEXES)
        assert len(calls) == index_count + 1
        for call in calls[:index_count]:
            statement = call[0][0]
            assert "CREATE INDEX" in statement
            assert "IF NOT EXISTS" in statement
        assert calls[-1][0][0] == "CALL db.awaitIndexes()"


class TestEnsureVectorIndex:
    def test_creates_index_when_missing(self):
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

        mock_result = MagicMock()
        mock_result.single.return_value = None
        mock_session.run.return_value = mock_result

        driver.ensure_vector_index(mock_driver, 768)

        calls = mock_session.run.call_args_list
        assert len(calls) == 2  # SHOW + CREATE
        assert "CREATE VECTOR INDEX" in calls[1][0][0]

    def test_skips_when_dimensions_match(self):
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

        mock_result = MagicMock()
        mock_result.single.return_value = {"options": {"indexConfig": {"vector.dimensions": 768}}}
        mock_session.run.return_value = mock_result

        driver.ensure_vector_index(mock_driver, 768)

        calls = mock_session.run.call_args_list
        assert len(calls) == 1  # only SHOW, no CREATE

    def test_recreates_when_dimensions_mismatch(self):
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

        mock_result = MagicMock()
        mock_result.single.return_value = {"options": {"indexConfig": {"vector.dimensions": 512}}}
        mock_session.run.return_value = mock_result

        driver.ensure_vector_index(mock_driver, 768)

        calls = mock_session.run.call_args_list
        assert len(calls) == 3  # SHOW + DROP + CREATE
        assert "DROP INDEX" in calls[1][0][0]
        assert "CREATE VECTOR INDEX" in calls[2][0][0]
