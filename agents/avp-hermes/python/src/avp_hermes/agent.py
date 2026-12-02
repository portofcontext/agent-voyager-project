"""One fresh process per Hermes run isolates its process-wide registries."""

import asyncio
import json
import os
import signal
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import JsonValue

from avp.agent_cli import TrajectorySink
from avp.recorder import Recorder
from avp.trajectory import Recording, parse_trajectory
from avp.utils.run_plan import plan_run
from avp_hermes import commission as cm
from avp_hermes.descriptor import describe


async def run(received: JsonValue, sink: TrajectorySink) -> None:
    rec = Recorder(sink)
    declared = describe()
    commission = await rec.begin(received, declared)
    if commission is None:
        return
    plan = plan_run(commission, declared)
    if refusal := cm.refusal(commission, plan):
        await rec.error("invalid_commission", refusal)
        return
    with TemporaryDirectory(prefix="avp-hermes-") as directory:
        root = Path(directory)
        home = root / "home"
        try:
            cm.profile(commission, home)
        except ValueError as exc:
            await rec.error("auth_error", str(exc))
            return
        source = root / "commission.json"
        source.write_text(json.dumps(received))
        output = root / "out" / "trajectory.json"
        # Hermes environment overrides must not re-enable profile/project discovery.
        referenced = cm.referenced_environment(commission)
        env = {
            k: v for k, v in os.environ.items() if not k.startswith("HERMES_") or k in referenced
        }
        env.update(
            HERMES_HOME=str(home),
            HERMES_ENABLE_PROJECT_PLUGINS="0",
            HERMES_SINGLE_QUERY_SESSION="1",
            HERMES_YOLO_MODE="1",
        )
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "avp_hermes.native",
            "run",
            "--commission",
            str(source),
            "--out",
            str(output),
            env=env,
            start_new_session=True,
            stdout=asyncio.subprocess.DEVNULL,
        )
        interrupted = False
        try:
            await process.wait()
        except asyncio.CancelledError:
            interrupted = True
            os.killpg(process.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(process.wait(), timeout=10)
            except TimeoutError:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
        if output.exists():
            trajectory = parse_trajectory(output.read_text())
            assets = {
                p.relative_to(output.parent).as_posix(): p.read_bytes()
                for p in output.parent.rglob("*")
                if p.is_file() and p != output
            }
            await sink(Recording(trajectory, assets))
        else:
            await rec.error(
                "agent_crash", f"Hermes worker exited {process.returncode} without a trajectory"
            )
            await rec.stop("interrupted" if interrupted else "error")
        if interrupted:
            raise asyncio.CancelledError
