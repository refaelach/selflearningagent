"""The company's back-office systems as an ordinary Hermes plugin, the way a company would plug
its own systems into Hermes. Each tool reads and writes the office file named by OFFICE_PATH.
The tools' code (office.py) is loaded by the runner before the agent starts; this plugin only
registers it."""
import json
import os
import sys


def register(ctx):
    office = sys.modules.get("office")
    if office is None:                      # loaded outside the runner: nothing to serve
        return

    def handler(name):
        def run(args, **kw):
            return json.dumps(office.Office(os.environ["OFFICE_PATH"]).call(name, args or {}))
        return run

    for sch in office.SCHEMAS:
        ctx.register_tool(name=sch["name"], toolset="office", schema=sch,
                          handler=handler(sch["name"]), description=sch.get("description", ""))
