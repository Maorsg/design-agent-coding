import unittest

from receipt_worker.adapters.textract import TextractClient
from receipt_worker.handler import _retry_throttle


class _FakeThrottle(Exception):
    def __init__(self) -> None:
        self.response = {"Error": {"Code": "ThrottlingException"}}


class TestThrottleRetry(unittest.IsolatedAsyncioTestCase):
    """Documents: Textract throttling triggers exponential backoff re-invocation (§5)."""

    def test_is_throttling_detects_code(self) -> None:
        self.assertTrue(TextractClient.is_throttling(_FakeThrottle()))
        self.assertFalse(TextractClient.is_throttling(RuntimeError("other")))

    async def test_retry_throttle_eventually_succeeds(self) -> None:
        n = {"c": 0}

        async def fn() -> str:
            n["c"] += 1
            if n["c"] < 3:
                raise _FakeThrottle()
            return "ok"

        out = await _retry_throttle(fn, is_throttle=TextractClient.is_throttling, initial_delay_s=0.01)
        self.assertEqual(out, "ok")
        self.assertEqual(n["c"], 3)


if __name__ == "__main__":
    unittest.main()
