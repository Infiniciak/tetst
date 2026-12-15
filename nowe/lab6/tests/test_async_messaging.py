from unittest.mock import MagicMock, patch

import pytest

from app.messaging import (
    BrokerUnavailableError,
    EventHandlingError,
    InMemoryEventBroker,
    RabbitEventBroker,
)


def test_in_memory_publish_and_consume_with_topic_wildcard():
    broker = InMemoryEventBroker()
    broker.bind_queue("notifications.q", "report.*")
    broker.publish("report.created", {"event_id": "evt-1", "report_id": 10})

    received = []
    count = broker.consume_available("notifications.q", received.append)

    assert count == 1
    assert received == [{"event_id": "evt-1", "report_id": 10}]
    assert broker.consume_available("notifications.q", received.append) == 0


def test_in_memory_outage_raises_broker_unavailable():
    broker = InMemoryEventBroker(down=True)

    with pytest.raises(BrokerUnavailableError):
        broker.publish("report.created", {"event_id": "evt-2"})


def test_in_memory_handler_failure_keeps_message_in_queue():
    broker = InMemoryEventBroker()
    broker.bind_queue("q1", "report.created")
    broker.publish("report.created", {"event_id": "evt-3"})

    def failing_handler(_event):
        raise RuntimeError("boom")

    with pytest.raises(EventHandlingError):
        broker.consume_available("q1", failing_handler)

    assert len(broker.queues["q1"]) == 1


def test_rabbit_consume_nacks_requeues_and_raises_event_handling_error():
    broker = RabbitEventBroker(amqp_url="amqp://guest:guest@127.0.0.1:5672/%2F")
    fake_channel = MagicMock()
    fake_channel.is_open = True
    fake_channel.basic_get.return_value = (
        MagicMock(delivery_tag=42),
        None,
        b'{"event_id": "evt-4"}',
    )
    fake_conn = MagicMock()
    fake_conn.is_open = True
    fake_conn.channel.return_value = fake_channel

    def bad_handler(_event):
        raise KeyError("missing field")

    with patch.object(broker, "_connect", return_value=fake_conn):
        with pytest.raises(EventHandlingError):
            broker.consume_available("reports.q", bad_handler)

    fake_channel.basic_nack.assert_called_once_with(delivery_tag=42, requeue=True)
    fake_conn.close.assert_called_once()