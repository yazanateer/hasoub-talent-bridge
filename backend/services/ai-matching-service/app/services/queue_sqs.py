"""SqsQueue: the cloud Background_Queue_Interface (infra-baseline 2.4; 4.4, 8.2).

ai-matching-service has two queues, each delivering to one handler: Parse_Jobs
(``QUEUE_URL``) and match tasks (``MATCH_QUEUE_URL``). The API process only
sends (``consumes_in_process`` is False); the Worker, ``python -m app.worker``,
consumes both.

A message carries only the job or task id; the row holds everything else, so a
redelivery is harmless (processing is idempotent, cv-upload-and-parsing 5.4). It
is deleted only after its handler returns. If the handler raises, or the Worker
stops while handling it, the message is visible again after the queue's
visibility timeout (300 s for parsing, longer than the slowest parse); after
``QUEUE_MAX_ATTEMPTS`` receives the redrive policy moves it to the dead-letter
queue. The match worker records its own retries and does not raise, so its
messages are deleted after one delivery, as with the local queue.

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

from app.services.queue import JobHandler

logger = logging.getLogger(__name__)

# Pause after a failed receive (throttling, network), so the loop never spins.
RECEIVE_BACKOFF_SECONDS = 5.0


def encode(job_id: uuid.UUID) -> str:
    return json.dumps({"id": str(job_id)})


def decode(body: str) -> uuid.UUID:
    return uuid.UUID(json.loads(body)["id"])


class SqsQueue:
    # The Worker process consumes; the API process only sends (design, Service runtime).
    consumes_in_process = False

    def __init__(
        self,
        *,
        name: str,
        queue_url: str,
        url_setting: str,
        region: str,
        max_attempts: int,
        client: Any = None,
        wait_seconds: int = 20,
    ) -> None:
        missing = [
            setting
            for setting, value in ((url_setting, queue_url), ("CLOUD_REGION", region))
            if not value.strip()
        ]
        if missing:
            raise ValueError(
                f"QUEUE_KIND='sqs' needs {', '.join(missing)}; set it in the environment"
            )
        self._name = name
        self._url = queue_url.strip()
        self._max_attempts = max_attempts
        self._wait_seconds = wait_seconds
        self._client = client or boto3.client("sqs", region_name=region.strip())
        self._consumer: asyncio.Task[None] | None = None

    async def enqueue(self, job_id: uuid.UUID) -> None:
        await asyncio.to_thread(
            self._client.send_message, QueueUrl=self._url, MessageBody=encode(job_id)
        )

    async def start(self, handler: JobHandler) -> None:
        if self._consumer is None:
            self._consumer = asyncio.create_task(
                self._consume(handler), name=f"sqs-{self._name}-queue"
            )

    async def _consume(self, handler: JobHandler) -> None:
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
                logger.exception("receiving from the %s queue failed; retrying", self._name)
                await asyncio.sleep(RECEIVE_BACKOFF_SECONDS)
                continue
            for message in response.get("Messages", []):
                await self._handle(handler, message)

    async def _handle(self, handler: JobHandler, message: dict[str, Any]) -> None:
        receives = int(message.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
        try:
            job_id = decode(message["Body"])
        except (ValueError, KeyError, TypeError):
            # Never handled; left for the redrive policy to move to the dead-letter queue.
            logger.error("unreadable %s message (receive %d)", self._name, receives)
            return
        try:
            await handler(job_id)
        except Exception:
            # Not deleted: visible again after the visibility timeout (8.2).
            logger.exception(
                "%s %s failed (attempt %d of %d)%s",
                self._name,
                job_id,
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
