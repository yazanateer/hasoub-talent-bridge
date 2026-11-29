"""``python -m app.worker``: the Worker that consumes the SQS queue (infra-baseline 2.3).

It builds the same app as the API process, so the handler, clients and
settings are identical, then only consumes until SIGTERM or SIGINT. With
QUEUE_KIND=local the queue is consumed inside the API process, and this command
refuses to start.
"""

import asyncio
import logging
import signal
import sys

logger = logging.getLogger("app.worker")


async def run(stopping: asyncio.Event | None = None) -> int:
    """Consume until ``stopping`` is set (SIGTERM or SIGINT when not given)."""
    from app.main import app

    state = app.state
    if getattr(state.queue, "consumes_in_process", True):
        print(
            "QUEUE_KIND=local is consumed inside the service; the Worker runs with QUEUE_KIND=sqs",
            file=sys.stderr,
        )
        return 2
    if stopping is None:
        stopping = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stopping.set)
    await state.queue.start(state.work_handler.handle)
    logger.info("worker consuming")
    await stopping.wait()
    await state.queue.stop()
    for client in (state.identity_client, state.job_client, state.candidate_client):
        await client.aclose()
    logger.info("worker stopped")
    return 0


def main() -> int:
    return asyncio.run(run())


if __name__ == "__main__":
    sys.exit(main())
