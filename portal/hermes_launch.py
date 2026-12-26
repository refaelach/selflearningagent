"""Starts Hermes for one employee. Runs under Hermes's own Python, never the portal's.

  python hermes_launch.py run    the employee's gateway (chat over HTTP on 127.0.0.1)
  python hermes_launch.py scan   stdin: JSON list of texts; stdout: the positions Hermes would block

Hermes is used as it is, but for seven things. The newest Claude models can't have thinking turned off, which
this Hermes version does not know yet (it would send the setting and get an error). And an employee opens its
skills but does not write them with Hermes's own tool: ours are tried first (portal/howto.py). And Hermes's own skill about setting
up Hermes, which it calls essential, is not in the employee's list. And a few of the texts Hermes adds to our
instructions are written for a programmer's assistant that writes its own skills. They told an employee not to
note how a job is done here, to repair skills with a tool it doesn't have, and to send people to Hermes's
website; `our_words` puts ours in their place. And its tool for looking at pictures also opens web addresses: the
employee's computer has no internet, and an address is a way to send something out, so it only opens files. And of all the connected tools it would hide every one behind a search: those for everyday
work stay in view, the others are found when they are needed. And it has a browser of its own, which comes on with ours because
both are called "browser": it runs programs beside Hermes, and has no internet here. It is taken away."""
import json
import sys

THINKING_ALWAYS_ON = ("claude-opus-5-6", "claude-sonnet-5-6")


NOTES = ("You have a notebook (the memory tool). It is with you in every conversation. How a job is done here goes in "
         "it too, when someone explains it or corrects you; at night that becomes a skill. When someone asks you for a skill now, you make it now: open skill-creator.")
NOTE_WHEN = ("WHEN: someone tells you something that will still matter next week: facts, changes, how they like things, "
             "and how a job is done here.\n\n")
SKILLS = ("## Skills\nThe jobs you know how to do here. Before you answer, look through this list. If one fits, even "
          "partly, you MUST open it with skill_view(name) and follow it, also when you think you know how: it says how it "
          "is done here. You open it without a word: people don't hear about it unless they ask.\n\n")


def our_words() -> None:
    """Fails loudly when Hermes's texts are not the ones these were written against."""
    import re

    from agent import prompt_builder as p, system_prompt as s
    from tools.memory_tool import MEMORY_SCHEMA as m
    for where, name in ((p, "build_memory_guidance"), (p, "_render_skills_index"), (s, "_active_profile_line"), (p, "build_environment_hints"), (s, "STEER_CHANNEL_NOTE"), (s, "_timestamp_line"),
                        (s, "HERMES_AGENT_HELP_GUIDANCE"), (s, "HERMES_AGENT_HELP_GUIDANCE_NO_SKILLS")):
        getattr(where, name)
    text, a = re.subn(r"WHEN: .*?\n\n", lambda _: NOTE_WHEN, m["description"], flags=re.S)
    text, b = re.subn(r" Reusable procedures belong in a skill, not memory\.", "", text)
    if (a, b) != (1, 1):
        raise RuntimeError("Hermes's memory tool has another text now: check our_words")
    m["description"] = text
    p.build_memory_guidance = lambda *a, **kw: NOTES
    s.HERMES_AGENT_HELP_GUIDANCE = s.HERMES_AGENT_HELP_GUIDANCE_NO_SKILLS = ""
    s._active_profile_line = lambda agent: ""
    p.build_environment_hints = lambda *a, **kw: ""              # which machine Hermes runs on, and how
    s.STEER_CHANNEL_NOTE = ""                                    # messages in the middle of an answer: we have none
    date = s._timestamp_line
    s._timestamp_line = lambda agent: "\n".join(x for x in date(agent).split("\n") if not x.startswith(("Model:", "Provider:", "Platform:")))
    # An answer with "MEDIA:" and a path would get a picture from this server put in it, whoever's it is.
    from gateway.platforms import api_server
    api_server._resolve_media_to_data_urls = lambda text: text
    theirs = p._render_skills_index

    def index(*a, **kw):
        text = theirs(*a, **kw)
        return SKILLS + text[text.index("<available_skills>"):text.index("</available_skills>")] + "</available_skills>" if text else ""
    p._render_skills_index = index


def only_files() -> None:
    from tools import image_source, vision_tools
    getattr(image_source, "_http_block_reason")                  # fails loudly when Hermes does this somewhere else now
    image_source._http_block_reason = lambda url: "You have no internet. You can only look at a file on your computer."
    v = vision_tools.VISION_ANALYZE_SCHEMA["parameters"]["properties"]["image_url"]
    v["description"] = "The path of the picture on your computer, like /private/receipt.jpg."


EVERYDAY = ("mcp__clock__", "mcp__internet__", "mcp__folders__",      # small, and used in any conversation
            "mcp__google__search_threads", "mcp__google__get_thread", "mcp__google__list_events")      # asked for most: looking them up first took seconds each time


def no_paths() -> None:
    """A picture that a tool shows is also kept beside Hermes, and its path stood in the answer: no use to an employee, who can't open it."""
    import re

    from tools.mcp import handlers, schema
    theirs = schema._mcp_result_with_native_images               # fails loudly when Hermes does this somewhere else now

    def seen(text, paths):
        got = theirs(text, paths)
        if isinstance(got, dict):
            for part in got["content"]:
                if part["type"] == "text":
                    part["text"] = re.sub(r"(\\n)?MEDIA:[^\s\"\\]+", "", part["text"])
            got["text_summary"] = re.sub(r"(\\n)?MEDIA:[^\s\"\\]+", "", got["text_summary"])
        return got
    schema._mcp_result_with_native_images = seen
    if hasattr(handlers, "_mcp_result_with_native_images"):
        handlers._mcp_result_with_native_images = seen


def in_view() -> None:
    """The rest (Google, the books, signing) is a list of names; what a tool takes is read when it is needed."""
    from tools import deferral as d
    theirs = d.is_deferrable_tool_name                           # fails loudly when Hermes does this somewhere else now
    d.is_deferrable_tool_name = lambda name, defer_tools=None: not name.startswith(EVERYDAY) and theirs(name, defer_tools)


def doors() -> None:
    """The other ends of the doors in the walls (portal/walls.py): this container has no network, only these sockets."""
    import os
    import socket
    import threading

    def pump(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def pass_on(one, kind, to):
        with one, socket.socket(kind) as other:
            try:
                other.connect(to)
            except OSError:
                return
            t = threading.Thread(target=pump, args=(one, other), daemon=True)
            t.start()
            pump(other, one)
            t.join()

    def serve(door, kind, to):
        while True:
            one, _ = door.accept()
            threading.Thread(target=pass_on, args=(one, kind, to), daemon=True).start()
    gate, model, api = map(int, os.environ.pop("PORTAL_DOORS").split(":"))
    ways = [(socket.AF_INET, ("127.0.0.1", port), socket.AF_UNIX, f"/doors/in/{name}.sock") for port, name in ((gate, "gate"), (model, "model"))]
    for here, at, there, to in [*ways, (socket.AF_UNIX, "/doors/out/api.sock", socket.AF_INET, ("127.0.0.1", api))]:
        door = socket.socket(here)
        door.bind(at)
        door.listen(64)
        threading.Thread(target=serve, args=(door, there, to), daemon=True).start()


def run() -> None:
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]          # our browser.py is not Hermes's `browser`
    if "PORTAL_DOORS" in os.environ:
        doors()
    from agent import anthropic_adapter as a
    a._MANDATORY_THINKING_CLAUDE_SUBSTRINGS += THINKING_ALWAYS_ON
    import tools.skill_manager_tool  # noqa: F401  (registers the tool, so that it can be taken away)
    from tools.registry import registry
    registry.deregister("skill_manage")
    from tools import browser_cdp_tool, browser_dialog_tool, browser_use_cli, browser_vault_tool  # noqa: F401  (the same)
    for name in [n for n in registry.get_all_tool_names() if n.startswith("browser_")]:
        registry.deregister(name)
    import agent.skill_utils
    agent.skill_utils.ESSENTIAL_SKILLS = frozenset()         # or "disabled" in the settings leaves it in the list
    our_words()
    only_files()
    no_paths()
    in_view()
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
