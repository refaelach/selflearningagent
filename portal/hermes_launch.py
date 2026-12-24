"""Starts Hermes for one employee. Runs under Hermes's own Python, never the portal's.

  python hermes_launch.py run    the employee's gateway (chat over HTTP on 127.0.0.1)
  python hermes_launch.py scan   stdin: JSON list of texts; stdout: the positions Hermes would block

Hermes is used as it is, but for three things. The newest Claude models can't have thinking turned off, which
this Hermes version does not know yet (it would send the setting and get an error). And an employee opens its
skills but does not write them itself: they are written at night and tested. And Hermes's own skill about setting
up Hermes, which it calls essential, is not in the employee's list."""
import json
import sys

THINKING_ALWAYS_ON = ("claude-opus-5-6", "claude-sonnet-5-6")


def run() -> None:
    from agent import anthropic_adapter as a
    a._MANDATORY_THINKING_CLAUDE_SUBSTRINGS += THINKING_ALWAYS_ON
    import tools.skill_manager_tool  # noqa: F401  (registers the tool, so that it can be taken away)
    from tools.registry import registry
    registry.deregister("skill_manage")
    import agent.skill_utils
    agent.skill_utils.ESSENTIAL_SKILLS = frozenset()         # or "disabled" in the settings leaves it in the list
    sys.argv = ["hermes", "gateway", "run"]
    from hermes_cli.main import main
    main()


def scan() -> None:
    """A handbook with one blocked line would be blocked whole, so such lines are found first."""
    from agent.prompt_builder import _scan_context_content
    texts = json.load(sys.stdin)
    json.dump([i for i, t in enumerate(texts) if _scan_context_content(t, "AGENTS.md") != t], sys.stdout)


if __name__ == "__main__":
    {"run": run, "scan": scan}[sys.argv[1]]()
