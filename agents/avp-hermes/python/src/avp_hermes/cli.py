"""AVP command line. Runtime imports occur only in an isolated worker."""

from avp.agent_cli import main as agent_cli_main
from avp_hermes.agent import run
from avp_hermes.descriptor import describe


def main() -> None:
    raise SystemExit(agent_cli_main(run=run, describe=describe, prog="avp-hermes-cli"))


if __name__ == "__main__":
    main()
