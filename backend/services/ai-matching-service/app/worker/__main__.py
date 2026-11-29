"""``python -m app.worker``: the Worker that consumes both SQS queues (infra-baseline 2.4).

It builds the same app as the API process, so the Parse_Job and match handlers,
clients and settings are identical, then only consumes until SIGTERM or SIGINT.
The reconciler and the job-alert dispatcher stay in the API process: they only
enqueue or take a database lock. With QUEUE_KIND=local the queues are consumed
inside the API process, and this command refuses to start.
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
    await state.queue.start(state.parse_worker.handle)
    await state.match_queue.start(state.match_worker.handle)
    logger.info("worker consuming the parse and match queues")
    await stopping.wait()
    await state.match_queue.stop()
    await state.match_worker.stop()
    await state.queue.stop()
    await state.close_clients()
    logger.info("worker stopped")
    return 0


def main() -> int:
    return asyncio.run(run())


if __name__ == "__main__":
    sys.exit(main())
