"""SqsQueue: the cloud background queue (infra-baseline 2.3; 4.4, 8.2).

The service's API process only sends (``consumes_in_process`` is False); the
Worker, ``python -m app.worker``, consumes. A message is deleted only after its
handler succeeds. If the handler fails, or the consumer stops while handling it,
the message becomes visible again after the queue's visibility timeout and is
retried; after ``QUEUE_MAX_ATTEMPTS`` receives the queue's redrive policy moves
it to the dead-letter queue, where an alarm fires (Terraform sets the same
number as ``maxReceiveCount``). So a restarted Worker loses nothing.

A message carries only ``(kind, application_id, cycle)``, as with LocalQueue:
the Application row holds the truth, so a redelivery is harmless. The log never
holds the message beyond its kind and application id.

boto3 is imported in this module only (infra-baseline 1.5).
"""

import asyncio
import contextlib
import json
import logging
import uuid
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import ApplicationServiceConfigError
from app.worker.queue import Handler, WorkItem, WorkKind

logger = logging.getLogger(__name__)

# Pause after a failed receive (throttling, network), so the loop never spins.
RECEIVE_BACKOFF_SECONDS = 5.0


def encode(item: WorkItem) -> str:
    return json.dumps(
        {"kind": item.kind.value, "application_id": str(item.application_id), "cycle": item.cycle}
    )


def decode(body: str) -> WorkItem:
    data = json.loads(body)
    return WorkItem(WorkKind(data["kind"]), uuid.UUID(data["application_id"]), int(data["cycle"]))


class SqsQueue:
    # The Worker process consumes; the API process only sends (design, Service runtime).
    consumes_in_process = False

    def __init__(
        self,
        *,
        queue_url: str,
        region: str,
        max_attempts: int,
        client: Any = None,
        wait_seconds: int = 20,
    ) -> None:
        missing = [
            setting
            for setting, value in (("QUEUE_URL", queue_url), ("CLOUD_REGION", region))
            if not value.strip()
        ]
        if missing:
            raise ApplicationServiceConfigError(
                f"QUEUE_KIND='sqs' needs {', '.join(missing)}; set it in the environment"
            )
        self._url = queue_url.strip()
        self._max_attempts = max_attempts
        self._wait_seconds = wait_seconds
        self._client = client or boto3.client("sqs", region_name=region.strip())
        self._consumer: asyncio.Task[None] | None = None

    async def enqueue(self, item: WorkItem) -> None:
        await asyncio.to_thread(
            self._client.send_message, QueueUrl=self._url, MessageBody=encode(item)
        )

    async def start(self, handler: Handler) -> None:
        if self._consumer is None:
            self._consumer = asyncio.create_task(self._consume(handler), name="sqs-work-queue")

    async def _consume(self, handler: Handler) -> None:
        while True:
            try:
                response = await asyncio.to_thread(
                    self._client.receive_message,
                    QueueUrl=self._url,
                    MaxNumberOfMessages=10,
                    WaitTimeSeconds=self._wait_seconds,
                    MessageSystemAttributeNames=["ApproximateReceiveCount"],
                )
            except (ClientError, BotoCoreError):
                logger.exception("receiving from the work queue failed; retrying")
                await asyncio.sleep(RECEIVE_BACKOFF_SECONDS)
                continue
            for message in response.get("Messages", []):
                await self._handle(handler, message)

    async def _handle(self, handler: Handler, message: dict[str, Any]) -> None:
        receives = int(message.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
        try:
            item = decode(message["Body"])
        except (ValueError, KeyError, TypeError):
            # Never handled; left for the redrive policy to move to the dead-letter queue.
            logger.error("unreadable work message (receive %d)", receives)
            return
        try:
            await handler(item)
        except Exception:
            # Not deleted: visible again after the visibility timeout (8.2).
            logger.exception(
                "work item %s for application %s failed (attempt %d of %d)%s",
                item.kind.value,
                item.application_id,
                receives,
                self._max_attempts,
                "; moving to the dead-letter queue" if receives >= self._max_attempts else "",
            )
            return
        await asyncio.to_thread(
            self._client.delete_message, QueueUrl=self._url, ReceiptHandle=message["ReceiptHandle"]
        )

    async def stop(self) -> None:
        if self._consumer is not None:
            self._consumer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._consumer
            self._consumer = None
