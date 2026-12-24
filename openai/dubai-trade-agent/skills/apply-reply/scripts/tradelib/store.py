"""Local project files. Everything lives in <workspace>/trade-agent-data."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .errors import TradeError

DATA_DIR = "trade-agent-data"
SCHEMA = 1


def slug(value, field, pattern=r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}"):
    value = str(value or "").strip()
    if not re.fullmatch(pattern, value):
        raise TradeError("bad_id", "%s must use only letters, digits, hyphens and underscores (up to 48 characters)." % field, value=value)
    return value


def parse_time(value, field="time"):
    """Accept a date or an ISO time. Returns UTC text that sorts correctly."""
    text = str(value).strip()
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise TradeError("bad_time", "%s must look like 2027-01-15 or 2027-01-15T09:30:00Z." % field, value=text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path, what="input"):
    path = Path(path).expanduser()
    if not path.is_file():
        raise TradeError("file_not_found", "There is no %s file at %s." % (what, path))
    try:
        # Decimals keep figures exact; money.dec refuses anything imprecise.
        data = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError) as error:
        raise TradeError("bad_json", "The %s file is not valid JSON: %s" % (what, error))
    if not isinstance(data, dict):
        raise TradeError("bad_json", "The %s file must contain one JSON object." % what)
    return data


def _plain(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    raise TypeError("cannot store %r" % type(value))


def dumps(data, **options):
    return json.dumps(data, ensure_ascii=False, default=_plain, **options)


class Store:
    def __init__(self, workspace):
        self.workspace = Path(workspace).expanduser().resolve()
        if not self.workspace.is_dir():
            raise TradeError("no_workspace", "The folder %s does not exist. Connect or create a working folder first." % self.workspace)
        self.root = self.workspace / DATA_DIR

    def _folder(self, path):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        return path

    def prepare(self):
        """Create the data folder. Its own .gitignore keeps it out of Git."""
        self._folder(self.root)
        ignore = self.root / ".gitignore"
        if not ignore.exists() or ignore.read_text(encoding="utf-8").strip() != "*":
            self.write(ignore, "*\n")

    def folder(self, project_id):
        if slug(project_id, "project").lower() in ("work", "comparisons"):
            raise TradeError("bad_id", "The name %s is reserved. Choose another project id." % project_id)
        return self.root / slug(project_id, "project")

    def comparison(self, comparison_id):
        """Folder of a multi-country comparison. These are kept apart from shipment projects."""
        return self.root / "comparisons" / slug(comparison_id, "id")

    def exists(self, project_id):
        return (self.folder(project_id) / "project.json").is_file()

    def projects(self):
        if not self.root.is_dir():
            return []
        return sorted(p.parent.name for p in self.root.glob("*/project.json"))

    def pick(self, project_id=None):
        """Use the named project, or the only one there is."""
        if project_id:
            if not self.exists(project_id):
                raise TradeError("no_project", "There is no project called %s in %s." % (project_id, self.root), projects=self.projects())
            return slug(project_id, "project")
        found = self.projects()
        if len(found) == 1:
            return found[0]
        raise TradeError("choose_project", "Name the project with --project." if found else "There is no project yet. Start one with init.", projects=found)

    def load(self, project_id):
        project = json.loads((self.folder(project_id) / "project.json").read_text(encoding="utf-8"))
        if project.get("schema") != SCHEMA:
            raise TradeError("newer_project", "This project was saved by a different version of the plugin.")
        return project

    def save(self, project):
        """One atomic write holds state and history together."""
        project["revision"] = project.get("revision", 0) + 1
        self.write(self.folder(project["id"]) / "project.json", dumps(project, indent=1) + "\n")

    def write(self, path, text):
        path = Path(path)
        if self.root != path and self.root not in path.parents:
            raise TradeError("outside_data_folder", "Refusing to write outside %s." % self.root)
        real_root, real_parent = self.root.resolve(), path.parent.resolve()
        if real_root != real_parent and real_root not in real_parent.parents:
            raise TradeError("outside_data_folder", "Refusing to write through a link that leaves %s." % self.root)
        self._folder(path.parent)
        handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise

    @contextmanager
    def lock(self, project_id):
        """Stop two sessions changing one project at the same moment."""
        folder = self._folder(self.folder(project_id))
        stream = open(folder / ".lock", "a")
        try:
            try:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise TradeError("busy", "Another session is updating this project. Try again in a moment.")
            except (ImportError, OSError):
                pass  # Some shared folders have no locking. Writes stay atomic.
            yield
        finally:
            stream.close()
