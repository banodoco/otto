"""Render ``omp-setup.sh`` from the published script and the reviewed ``omp-job.py``.

The worker-side ``omp-job`` is one heredoc inside the much larger ``omp-setup.sh``
that is promoted to S3. The repository reviews only that heredoc, as
``omp-job.py``. Rendering replaces exactly that body in the published script and
touches nothing else, so promotion is the operator's separately authorized step:
diff the result against the live object first, and refuse to promote it if the
live object differs from the script rendered from.

    python3 -m driver.omp_setup PUBLISHED_OMP_SETUP.sh > omp-setup.sh
"""

from __future__ import annotations

import sys
from pathlib import Path

JOB_SOURCE = Path(__file__).with_name("omp-job.py")
_OPEN = "cat >.local/bin/omp-job.new.$$ <<'JOB'\n"
_CLOSE = "\nJOB\n"


def render(published: str, job_source: str) -> str:
    """``published`` with its ``omp-job`` heredoc replaced by ``job_source``.

    Refuses a script that does not carry exactly one such heredoc, and a job
    source that would end it early.
    """

    if published.count(_OPEN) != 1:
        raise ValueError("expected exactly one omp-job heredoc in the published omp-setup.sh")
    before, rest = published.split(_OPEN)
    old, closed, after = rest.partition(_CLOSE)
    if not closed or not old.startswith("#!/usr/bin/python3"):
        raise ValueError("the omp-job heredoc is not the runner this renderer replaces")
    if any(line == "JOB" for line in job_source.splitlines()):
        raise ValueError("omp-job.py contains the heredoc terminator")
    return before + _OPEN + job_source.rstrip("\n") + "\n" + _CLOSE + after


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("usage: python3 -m driver.omp_setup PUBLISHED_OMP_SETUP.sh\n")
        return 2
    sys.stdout.write(render(Path(argv[1]).read_text(), JOB_SOURCE.read_text()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
