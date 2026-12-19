import asyncio
import json
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import sync_to_async
from django.utils import timezone


class MarketQuoteConsumer(AsyncWebsocketConsumer):
    """Single-symbol WebSocket quote stream."""

    async def connect(self):
        self.symbol = self.scope["url_route"]["kwargs"].get("symbol", "NIFTY50")
        await self.accept()
        snapshot = await self._get_snapshot(self.symbol)
        await self.send(text_data=json.dumps(snapshot))

    async def receive(self, text_data=None, bytes_data=None):
        snapshot = await self._get_snapshot(self.symbol)
        await self.send(text_data=json.dumps(snapshot))

    @sync_to_async
    def _get_snapshot(self, symbol: str) -> dict:
        from apps.market_data.models import QuoteSnapshot
        from apps.market_data.realtime import build_price_update_payload

        quote = (
            QuoteSnapshot.objects.select_related("instrument", "instrument__exchange")
            .filter(instrument__symbol__iexact=symbol)
            .first()
        )
        if not quote:
            return {"symbol": symbol, "available": False, "timestamp": timezone.now().isoformat()}
        return build_price_update_payload(quote.instrument, quote, simulate_demo_tick=False)


class MarketStreamConsumer(AsyncWebsocketConsumer):
    """Shared multiplexed WebSocket stream supporting multiple instrument subscriptions."""

    async def connect(self):
        self.subscribed_ids: set[int] = set()
        self.simulate_tick: bool = False
        self._stream_task: asyncio.Task | None = None
        await self.accept()
        await self.send(
            text_data=json.dumps(
                {"type": "connection_ack", "timestamp": timezone.now().isoformat()}
            )
        )

    async def disconnect(self, close_code):
        if self._stream_task and not self._stream_task.done():
            self._stream_task.cancel()

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            msg = json.loads(text_data)
        except json.JSONDecodeError:
            return

        action = msg.get("action")
        if action == "subscribe":
            ids = [int(i) for i in msg.get("instrument_ids", []) if str(i).isdigit()]
            self.subscribed_ids.update(ids[:60])
            self.simulate_tick = bool(msg.get("simulate_tick", False))
            await self._push_batch()
            if not self._stream_task or self._stream_task.done():
                self._stream_task = asyncio.create_task(self._stream_loop())
        elif action == "unsubscribe":
            ids = {int(i) for i in msg.get("instrument_ids", []) if str(i).isdigit()}
            self.subscribed_ids -= ids
        elif action == "ping":
            await self.send(text_data=json.dumps({"type": "pong", "timestamp": timezone.now().isoformat()}))

    async def _stream_loop(self):
        try:
            while self.subscribed_ids:
                await asyncio.sleep(2.0)
                if self.subscribed_ids:
                    await self._push_batch()
        except asyncio.CancelledError:
            pass

    async def _push_batch(self):
        if not self.subscribed_ids:
            return
        updates = await self._fetch_batch(sorted(self.subscribed_ids), self.simulate_tick)
        await self.send(
            text_data=json.dumps(
                {
                    "type": "batch_update",
                    "updates": updates,
                    "timestamp": timezone.now().isoformat(),
                }
            )
        )

    @sync_to_async
    def _fetch_batch(self, ids: list[int], simulate_tick: bool) -> list[dict]:
        from apps.market_data.realtime import get_batch_quotes

        return get_batch_quotes(ids, simulate_demo_tick=simulate_tick)
