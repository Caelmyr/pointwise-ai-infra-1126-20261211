from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lagfolio.desk import Desk
from lagfolio.examples import manifest, pulse


class Example(TestCase):
    def setUp(self):
        self.desk = self.memory_desk()

    def memory_desk(self):
        desk = Desk(":memory:")
        self.addCleanup(desk.cabinet.close)
        return desk

    def use_disk(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "desk.sqlite3"
        self.desk = Desk(self.path)

    def call(self, action, data=None, **params):
        return self.desk.call(action, data if data is not None else params)

    def opened(self, run="routine", overlap=0):
        self.call("open", manifest(run, overlap))

    def observations(self, *rows, run="routine", packet="pulse"):
        return self.call("upload", run=run, packet=packet, observations=list(rows))

    def sealed(self, band=(4, 6), overlap=0):
        self.opened(overlap=overlap)
        self.observations(pulse("first", "A", "B", *band))
        return self.call("seal", run="routine")

    def published(self, overlap=0):
        self.sealed(overlap=overlap)
        return self.call("issue", run="routine", edition="today")

    def card(self, revision=1, guard=2, run="routine", socket="top", witnesses=()):
        if revision == 1:
            self.call("connect", reader="image", station="ops")
        return self.call(
            "slide",
            reader="image",
            revision=revision,
            guard=guard,
            run=run,
            socket=socket,
            witnesses=list(witnesses),
        )

    def collect(self, tick=0, request="receive"):
        return self.call(
            "collect", edition="today", reader="image", request=request, tick=tick
        )
