import json
import os
from typing import Any, Callable
import pika


class BrokerUnavailableError(RuntimeError):
    pass


class RabbitEventBroker:

    def __init__(
        self,
        amqp_url: str | None = None,
        exchange_name: str = "pawoom.events",
    ) -> None:
        self.amqp_url = amqp_url or os.getenv(
            "RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F"
        )
        self.exchange_name = exchange_name

    def _connect(self) -> pika.BlockingConnection:
        try:
            params = pika.URLParameters(self.amqp_url)
            params.socket_timeout = 3.0
            params.blocked_connection_timeout = 3.0
            return pika.BlockingConnection(params)
        except Exception as exc:
            raise BrokerUnavailableError(f"Cannot connect to RabbitMQ: {exc}") from exc

    def bind_queue(self, queue_name: str, routing_key: str) -> None:
        conn = self._connect()
        try:
            channel = conn.channel()
            channel.exchange_declare(
                exchange=self.exchange_name,
                exchange_type="topic",
                durable=True,
            )
            channel.queue_declare(queue=queue_name, durable=True)
            channel.queue_bind(
                exchange=self.exchange_name,
                queue=queue_name,
                routing_key=routing_key,
            )
        except BrokerUnavailableError:
            raise
        except Exception as exc:
            raise BrokerUnavailableError(f"RabbitMQ bind_queue failed: {exc}") from exc
        finally:
            if conn.is_open:
                conn.close()

    def publish(self, routing_key: str, event: dict[str, Any]) -> None:
        conn = self._connect()
        try:
            channel = conn.channel()
            channel.exchange_declare(
                exchange=self.exchange_name,
                exchange_type="topic",
                durable=True,
            )
            body = json.dumps(event).encode("utf-8")
            channel.basic_publish(
                exchange=self.exchange_name,
                routing_key=routing_key,
                body=body,
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=pika.DeliveryMode.Persistent,
                    message_id=str(event.get("event_id", "")),
                ),
            )
        except BrokerUnavailableError:
            raise
        except Exception as exc:
            raise BrokerUnavailableError(f"RabbitMQ publish failed: {exc}") from exc
        finally:
            if conn.is_open:
                conn.close()

    def consume_available(
        self, queue_name: str, handler: Callable[[dict[str, Any]], None]
    ) -> int:
        conn = self._connect()
        processed = 0
        try:
            channel = conn.channel()
            while True:
                method_frame, _properties, body = channel.basic_get(
                    queue=queue_name, auto_ack=False
                )
                if method_frame is None:
                    break
                try:
                    event = json.loads(body.decode("utf-8"))
                    handler(event)
                except Exception:
                    channel.basic_nack(
                        delivery_tag=method_frame.delivery_tag, requeue=True
                    )
                    raise
                else:
                    channel.basic_ack(delivery_tag=method_frame.delivery_tag)
                    processed += 1
        except BrokerUnavailableError:
            raise
        except (ValueError, LookupError):
            raise
        except Exception as exc:
            raise BrokerUnavailableError(f"RabbitMQ consume failed: {exc}") from exc
        finally:
            if conn.is_open:
                conn.close()
        return processed


class InMemoryEventBroker:
    def __init__(self, down: bool = False) -> None:
        self.down = down
        self.bindings: dict[str, list[str]] = {}
        self.queues: dict[str, list[dict[str, Any]]] = {}
        self.published: list[tuple[str, dict[str, Any]]] = []

    def _check_available(self) -> None:
        if self.down:
            raise BrokerUnavailableError("Simulated RabbitMQ outage")

    def bind_queue(self, queue_name: str, routing_key: str) -> None:
        self._check_available()
        self.bindings.setdefault(routing_key, [])
        if queue_name not in self.bindings[routing_key]:
            self.bindings[routing_key].append(queue_name)
        self.queues.setdefault(queue_name, [])

    def publish(self, routing_key: str, event: dict[str, Any]) -> None:
        self._check_available()
        self.published.append((routing_key, dict(event)))
        for queue_name in self.bindings.get(routing_key, []):
            self.queues.setdefault(queue_name, []).append(dict(event))

    def consume_available(
        self, queue_name: str, handler: Callable[[dict[str, Any]], None]
    ) -> int:
        self._check_available()
        queue = self.queues.setdefault(queue_name, [])
        processed = 0
        while queue:
            event = queue[0]
            handler(dict(event))
            queue.pop(0)
            processed += 1
        return processed