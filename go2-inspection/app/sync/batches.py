"""按采集日期汇集原件。用户点击预检时才冻结本轮清单，后到文件留给下一批。"""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import RLock

from ..errors import ValidationError
from ..offline_preflight import batch_identifier
from .mirror import Mirror, below, checksum
from .transport import Entry


class Snapshots:
    def __init__(self, mirror: Mirror):
        self.mirror = mirror
        self.root = mirror.config.root
        self.lock = RLock()
        self.ready: dict[str, list[tuple[Entry, str]]] = {}
        self.sealed: dict[str, Path] = {}
        self.consumed: dict[str, int] = {}
        self.pending: dict[str, list[tuple[Entry, str]]] = {}
        self.loaded = False
        self._counts = {}
        self._sources = {}

    def load(self):
        with self.lock:
            if self.loaded:
                return
            batches = below(self.root, "batches")
            batches.mkdir(parents=True, exist_ok=True)
            for path in batches.glob("direct-*/.source.json"):
                self._register(below(self.root, str(path.relative_to(self.root))))
            for path in below(self.root, "state").glob("ready-????????.json"):
                rows = json.loads(below(self.root, str(path.relative_to(self.root))).read_text("utf8"))
                files = [(Entry(**e), digest) for e, digest in rows]
                if files and all(self.mirror.path(e).is_file() for e, _ in files):
                    self.ready[files[0][0].day] = files
            self._refresh()
            self.loaded = True

    def _register(self, marker: Path):
        sizes = json.loads(marker.read_text("utf8"))
        self.sealed[marker.parent.name] = marker.parent
        for name, end in sizes.items():
            self.consumed[name] = max(end, self.consumed.get(name, 0))

    def publish(self, day: str, verified: list[tuple[Entry, str]]):
        with self.lock:
            if self.ready.get(day) == verified:
                return
            target = below(self.root, f"state/ready-{day}.json")
            temporary = below(self.root, f"state/ready-{day}.tmp")
            temporary.write_text(json.dumps([(asdict(e), d) for e, d in verified]), "utf8")
            temporary.replace(target)
            self.ready[day] = verified
            self._refresh()

    def _refresh(self):
        drafts = {}
        for files in self.ready.values():
            fresh = [(e, d) for e, d in files if e.size > self.consumed.get(e.name, 0)]
            if any(not e.name.endswith(".csv") for e, _ in fresh):
                drafts[batch_identifier(e.name for e, _ in fresh)] = fresh
        counts = {}
        for key, files in drafts.items():
            rows = 0
            for e, _ in files:
                if e.name.endswith(".csv"):
                    with self.mirror.path(e).open("rb") as stream:
                        stream.seek(self.consumed.get(e.name, 0))
                        if not stream.tell():
                            stream.readline()
                        rows += sum(1 for _ in stream)
            counts[key] = (sum(e.name.endswith(".jpg") for e, _ in files), rows,
                           sum(e.name.endswith(".png") for e, _ in files))
        self._counts = counts
        self.pending = drafts
        # 只发布完整的索引，HTTP 列表读取不等待大批次复制和逐文件校验。
        self._sources = {**dict.fromkeys(drafts, self.root / "incoming"), **self.sealed}

    def counts(self, batch_id):
        return self._counts.get(batch_id)

    def sources(self) -> dict[str, Path]:
        return self._sources.copy()

    def resolve(self, batch_id: str, preflight, manual: Path | None = None) -> Path:
        """仅导入时复制不可变快照。传输线程只原子替换 CSV，不原地改写。"""
        with self.lock:
            if batch_id in self.sealed:
                return below(self.root, f"batches/{batch_id}")
            files = self.pending.get(batch_id)
            if not files:
                raise ValidationError("同步清单已变化，请刷新后重新导入")
            try:
                self.mirror.check_space(sum(e.size for e, _ in files))
                target = below(self.root, f"batches/{batch_id}")
                with TemporaryDirectory(dir=target.parent) as tmp:
                    staging = Path(tmp) / "batch"
                    for folder in ("visible", "thermal", "gas"):
                        (staging / folder).mkdir(parents=True)
                    for entry, digest in files:
                        source = self.mirror.path(entry)
                        if manual is not None:
                            other = below(manual, entry.name)
                            if not other.is_file() or checksum(other) != digest:
                                raise ValidationError(f"手动目录与自动原件同名但内容不同：{entry.name}")
                        dest = staging / entry.name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, dest)
                        if checksum(dest) != digest:
                            raise ValidationError("同步文件更新或损坏，请等待下一轮同步")
                        start = self.consumed.get(entry.name, 0)
                        if start and entry.name.endswith(".csv"):
                            # 日志源文件持续追加。原件留在 incoming，快照只保留本轮行。
                            with dest.open("rb") as src, dest.with_suffix(".new").open("wb") as out:
                                out.write(src.readline())
                                src.seek(start)
                                shutil.copyfileobj(src, out)
                            dest.with_suffix(".new").replace(dest)
                    preflight(staging)
                    (staging / ".source.json").write_text(
                        json.dumps({e.name: e.size for e, _ in files}), "utf8"
                    )
                    if target.exists():
                        raise ValidationError("同名批次已存在，请核对保存目录")
                    staging.rename(target)
                self._register(target / ".source.json")
                self._refresh()
                return target
            except (OSError, ValueError) as exc:
                raise ValidationError(f"保存同步批次失败：{exc}") from exc
