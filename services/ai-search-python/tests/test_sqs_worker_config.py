from unittest.mock import Mock

from app.config import Settings
from app.worker import create_sqs_client


def test_database_url_is_built_from_injected_secret_fields():
    settings = Settings(
        db_host="db.example",
        db_port=5432,
        db_name="commerce",
        db_username="commerce-user",
        db_password="secret@value",
    )

    assert settings.database_url == (
        "postgresql://commerce-user:secret%40value@db.example:5432/commerce"
    )


def test_database_url_takes_precedence_over_secret_fields():
    settings = Settings(
        database_url="postgresql://local/db",
        db_host="db.example",
        db_name="commerce",
        db_username="commerce",
        db_password="secret",
    )

    assert settings.database_url == "postgresql://local/db"


def test_real_aws_client_omits_endpoint_and_default_static_credentials(monkeypatch):
    client = Mock()
    create_client = Mock(return_value=client)
    monkeypatch.setattr("app.worker.boto3.client", create_client)

    create_sqs_client(
        Settings(
            database_url="postgresql://unused",
            aws_sqs_endpoint="   ",
            sqs_catalog_events_queue_url="https://sqs.ap-south-1.amazonaws.com/123/events",
        )
    )

    create_client.assert_called_once_with("sqs", region_name="ap-south-1")


def test_localstack_client_uses_endpoint_and_local_credentials(monkeypatch):
    client = Mock()
    create_client = Mock(return_value=client)
    monkeypatch.setattr("app.worker.boto3.client", create_client)

    create_sqs_client(
        Settings(
            database_url="postgresql://unused",
            aws_sqs_endpoint="http://localhost:4566",
        )
    )

    create_client.assert_called_once_with(
        "sqs",
        region_name="ap-south-1",
        endpoint_url="http://localhost:4566",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


def test_real_aws_client_includes_only_explicit_nonempty_credentials(monkeypatch):
    create_client = Mock()
    monkeypatch.setattr("app.worker.boto3.client", create_client)

    create_sqs_client(
        Settings(
            database_url="postgresql://unused",
            aws_access_key_id="explicit-key",
            aws_secret_access_key=" ",
        )
    )

    create_client.assert_called_once_with(
        "sqs",
        region_name="ap-south-1",
        aws_access_key_id="explicit-key",
    )
