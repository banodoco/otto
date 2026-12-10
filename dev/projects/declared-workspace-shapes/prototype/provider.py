"""Bridge into the unchanged Otto registration boundary, in disposable copies."""
from pathlib import Path
import sys
import tomllib

# The manager stages the experiment beside this bridge. No consumer adapter
# import and no private Otto imports are needed for the Marketing candidate.
sys.path.insert(0, str(Path(__file__).parent))
from shapes import Engine
from local_policy import FUNCTIONS
from projections import declared_views
from otto.checks import Check
from otto.records import RecordBatch, read_record


def engine_for(workspace):
    declaration = tomllib.loads((workspace.root / "ds1-shapes.toml").read_text(encoding="utf-8"))
    records = [record for kind in workspace.record_kinds if kind.reader != "adapter"
               for path in workspace.sources[kind.name]
               for record in read_record(workspace, kind, path).records]
    return Engine(workspace.root, records, declaration, FUNCTIONS)


def load_header_links(workspace):
    engine = engine_for(workspace)
    return RecordBatch((), engine.edges())


def register_checks(workspace):
    return (Check("ds1-shapes", "always", "Check declared DS-1 shapes and named local policy",
                  lambda context: engine_for(workspace).errors()),)


def register_views(workspace):
    return declared_views(engine_for(workspace))
