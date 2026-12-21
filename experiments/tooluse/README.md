# Tool-use pilot: does sleep make the agent better at office work done through tools?

The office manager's own list (from the partner's family office, a staffing company for foreign
construction workers) gave four processes: medical forms, workers who ran away, salary advances
and month-end payroll. `days.py` turns them into five workdays.

- `office.py`: the company's systems as 12 ordinary tools: Medical WhatsApp group, inbox and
  email, workers sheet, the authority's departure report, Rav-Kav passes and health policies,
  payroll and reminders. Realistic replies and errors; nothing tells the agent they are not real.
  All people and numbers are made up. `office_plugin/` plugs them into Hermes as an ordinary
  plugin (stock Hermes shows plugin tools through its tool_search bridge).
- `days.py`: what arrives each morning, what the office manager (Orly) writes, WhatsApp style
  (typos, small talk, corrections), and the answer key (written in the Claude Code session).
  Each process is explained once; later days only say "handle the inbox". Graded on the
  office's state, not on what the agent says. `CHATTER_REVIEW.md` lists it all for review.
- `run.py`: two arms, both full stock Hermes (every default tool, SOUL.md with the company's
  identity line, background memory/skill review, past-chat search, default compression), each
  agent as its own Unix user. The dreamer arm adds the dreamer plugin. Five days, exams on
  days 3 and 5 in fresh sessions on a copy of the office and home.
- The night (dreamer) is started by Hermes itself: when the day's session ends, the dreamer
  plugin hands the whole session to the model server, which sleeps on what the world told the
  agent (the manager's messages, the group, emails, the authority's replies) and practises the
  agent's own tool calls that worked (`sleepcycle/toolpractice.py`). A held-out share of those
  calls gates the new adapter. No answer key in the night.

Known limits, before any result:
- A call that runs without error can still be wrong. Practice repeats it.
- 5 days and 14 exam tasks is a pilot: too small for a significance test on its own.
- Practice examples use a short system prompt (role line + only the tools called that day), not
  Hermes's full one, to fit the 4096-token training length.

```
python experiments/tooluse/run.py --out /opt/run/tooluse
```

Not run yet on the GPU.
