import httpx
import pytest

from aptekabot import texts
from aptekabot.api import Api, ApiError


@pytest.mark.parametrize(("status", "body"), [(404, {}), (200, {}), (200, None), (200, {"ok": "false"}), (503, {})])
async def test_no_false_positive_integrity(status, body):
    transport = httpx.MockTransport(lambda req: httpx.Response(status, json=body))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        api = Api(client)
        with pytest.raises(ApiError):
            await api.integrity()
        if status == 404:
            assert await api.whois(1) is None
    assert "✅" not in texts.integrity_text(body)
