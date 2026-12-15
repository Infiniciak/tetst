import fnmatch
import json
import os
import re
from typing import Any, Callable

import pika


class BrokerUnavailableError(RuntimeError):
    pass


class EventHandlingError(RuntimeError):
    pass

class PermanentEventError(RuntimeError):
    pass


def _topic_matches(pattern: str, routing_key: str) -> bool:
    if pattern == routing_key:
        return True
    regex_parts = []
    for token in pattern.split("."):
        if token == "#":
            regex_parts.append(".*")
        elif token == "*":
            regex_parts.append("[^.]+")
        else:
            regex_parts.append(fnmatch.translate(token)[:-2])

    return re.fullmatch(r"\.".join(regex_parts), routing_key) is not None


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
            raise BrokerUnavailableError(f"Nie można połączyć się z RabbitMQ: {exc}") from exc

    def _declare_exchange(self, channel: Any) -> None:
        channel.exchange_declare(
            exchange=self.exchange_name,
            exchange_type="topic",
            durable=True,
        )

    def bind_queue(self, queue_name: str, routing_key: str) -> None:
        conn = self._connect()
        try:
            channel = conn.channel()
            self._declare_exchange(channel)
            channel.queue_declare(queue=queue_name, durable=True)
            channel.queue_bind(
                exchange=self.exchange_name,
                queue=queue_name,
                routing_key=routing_key,
            )
        except BrokerUnavailableError:
            raise
        except Exception as exc:
            raise BrokerUnavailableError(f"Błąd bind_queue w RabbitMQ: {exc}") from exc
        finally:
            if conn.is_open:
                conn.close()

    def publish(self, routing_key: str, event: dict[str, Any]) -> None:
        conn = self._connect()
        try:
            channel = conn.channel()
            self._declare_exchange(channel)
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
            raise BrokerUnavailableError(f"Błąd publish w RabbitMQ: {exc}") from exc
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
                channel.queue_declare(queue=queue_name, durable=True)
                while True:
                    method_frame, _properties, body = channel.basic_get(
                        queue=queue_name, auto_ack=False
                    )
                    if method_frame is None:
                        break

                    try:
                        event = json.loads(body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as decode_exc:
                        try:
                            if channel.is_open:
                                channel.basic_nack(
                                    delivery_tag=method_frame.delivery_tag,
                                    requeue=False,
                                )
                        except Exception as nack_exc:
                            raise BrokerUnavailableError(
                                f"Błąd nack w RabbitMQ: {nack_exc}"
                            ) from decode_exc
                        continue

                    if not isinstance(event, dict):
                        try:
                            if channel.is_open:
                                channel.basic_nack(
                                    delivery_tag=method_frame.delivery_tag,
                                    requeue=False,
                                )
                        except Exception as nack_exc:
                            raise BrokerUnavailableError(
                                f"Błąd nack w RabbitMQ: {nack_exc}"
                            ) from nack_exc
                        continue

                    if "event_type" not in event and method_frame.routing_key:
                        event["event_type"] = method_frame.routing_key

                    try:
                        handler(event)
                    except PermanentEventError as perm_exc:
                        try:
                            if channel.is_open:
                                channel.basic_nack(
                                    delivery_tag=method_frame.delivery_tag,
                                    requeue=False,
                                )
                        except Exception as nack_exc:
                            raise BrokerUnavailableError(
                                f"Błąd nack w RabbitMQ: {nack_exc}"
                            ) from perm_exc
                        continue
                    except Exception as exc:
                        try:
                            if channel.is_open:
                                channel.basic_nack(
                                    delivery_tag=method_frame.delivery_tag,
                                    requeue=True,
                                )
                        except Exception as nack_exc:
                            raise BrokerUnavailableError(
                                f"Błąd nack w RabbitMQ: {nack_exc}"
                            ) from nack_exc
                        raise EventHandlingError(
                            f"Błąd obsługi zdarzenia dla kolejki '{queue_name}': {exc}"
                        ) from exc
                    else:
                        try:
                            channel.basic_ack(delivery_tag=method_frame.delivery_tag)
                        except Exception as ack_exc:
                            raise BrokerUnavailableError(
                                f"Błąd ack w RabbitMQ: {ack_exc}"
                            ) from ack_exc
                        processed += 1
           except (BrokerUnavailableError, EventHandlingError):
                raise
           except Exception as exc:
                raise BrokerUnavailableError(f"Błąd consume w RabbitMQ: {exc}") from exc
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
            raise BrokerUnavailableError("Symulowana awaria RabbitMQ")

    def bind_queue(self, queue_name: str, routing_key: str) -> None:
        self._check_available()
        queues = self.bindings.setdefault(routing_key, [])
        if queue_name not in queues:
            queues.append(queue_name)
        self.queues.setdefault(queue_name, [])

    def publish(self, routing_key: str, event: dict[str, Any]) -> None:
        self._check_available()
        self.published.append((routing_key, dict(event)))
        delivered_to: set[str] = set()
        for pattern, queue_names in self.bindings.items():
            if _topic_matches(pattern, routing_key):
                for queue_name in queue_names:
                    if queue_name not in delivered_to:
                        self.queues.setdefault(queue_name, []).append(dict(event))
                        delivered_to.add(queue_name)

    def consume_available(
        self, queue_name: str, handler: Callable[[dict[str, Any]], None]
    ) -> int:
        self._check_available()
        queue = self.queues.setdefault(queue_name, [])
        processed = 0
        while queue:
            event = dict(queue[0])
            try:
                handler(event)
            except EventHandlingError:
                raise
            except Exception as exc:
                raise EventHandlingError(
                    f"Błąd obsługi zdarzenia dla kolejki '{queue_name}': {exc}"
                ) from exc
            queue.pop(0)
            processed += 1
        return processed