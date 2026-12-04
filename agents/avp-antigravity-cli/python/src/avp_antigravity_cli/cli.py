"""The AVP command line; describe and ping do not start Antigravity."""

from avp.agent_cli import main as agent_main
from avp_antigravity_cli.agent import run
from avp_antigravity_cli.descriptor import describe


def main() -> int:
    return agent_main(run=run, describe=describe, prog="avp-antigravity-cli")


if __name__ == "__main__":
    raise SystemExit(main())
