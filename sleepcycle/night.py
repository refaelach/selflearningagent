"""One night of sleep, following zero-day-proof `rig/dreaming/loop.py::dream_seq`:

    WAKE -> DEEP SLEEP (comprehension adapter) -> REM rounds (ReST-EM, gated)
         -> [RE-SLEEP cycles] -> upward distillation (gated) -> report

    python -m sleepcycle.night --day path/to/day --out runs/night1 [--memory MEMORY.md]
                               [--init-adapter runs/night0/adapter] [--replay runs/night0/kept.jsonl]

Two adapters, as in the original: the comprehension adapter (trained on the session's
question -> answer pairs) is used ONLY to dream; the task adapter is trained as a FRESH LoRA from
the base model on everything kept so far (replay from earlier nights + this night's learned
self-edits), so the task learning is not diluted by comprehension. Each round's candidate is kept
only if held-out recall improves AND retention vs the base model stays above the floor (this
repo's oracle-free gate); `rounds` is a cap, and a cycle stops at the first round that doesn't
improve (plateau).

Outputs in --out: adapter/ (the night's best), kept.jsonl (replay for tomorrow), report.json,
dreams.jsonl (every dream with its band, expert and why it was kept or dropped).
"""
import argparse
import itertools
import json
import os
import random
import shutil
from dataclasses import asdict

from . import benchmark, gate, jobpractice, longterm, nrem, rehearse, rem, rulepractice, toolpractice
from . import judge as J
from .backends import log, scale_adapter
from .config import DEFAULT, ModelConfig
from .consolidate import (MEMORY_SYSTEM, PREFERENCE_PROMPT, RECALL_PROMPT, change_probes,
                          change_requests, changed_facts, distill_examples, practice_requests, rules)
from .day import Episode, load_day
from .experts import ExpertPool
from .factlog import factlog
from .organize import grounded as from_line, organize
from .reward import normalize


def _write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _append_jsonl(path, rows):
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _read_jsonl(path):
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def _judge(trainer, adapter, hold_p, reference, best_recall, floor, judge, strict=True,
           drift=None, drift_floor=0.0, ties=False, samples_path=None):
    """(recall, retention, kept, drift agreement or None). The drift check runs only on a
    candidate that already passed recall and retention. With samples_path, the gate's answers
    (recall rows, and drift rows whose pick differs from the base model's) are appended there."""
    gen = trainer.generator_with(adapter)
    rows = [] if samples_path else None
    recall, retention = gate.recall_and_retention(gen, hold_p, reference, judge, rows)
    ok = (gate.accept(recall, best_recall, retention, floor, ties) if strict
          else recall >= best_recall and retention >= floor)
    agree = None
    if ok and drift:
        items, base_rows = drift
        scored = benchmark.score(gen, items)["rows"]
        agree = benchmark.agreement(scored, base_rows)
        ok = agree >= drift_floor
        if rows is not None:
            base = {r["id"]: r for r in base_rows}
            rows += [{"drift_id": r["id"], "answer": r["answer"], "pick": r["pick"],
                      "base_answer": base[r["id"]]["answer"], "base_pick": base[r["id"]]["pick"]}
                     for r in scored if r["id"] in base and r["pick"] != base[r["id"]]["pick"]][:20]
    if rows is not None:
        _append_jsonl(samples_path, [dict(r, adapter=str(adapter)) for r in rows])
    return recall, retention, ok, agree


def weaken(adapter: str, factor: float = 0.5) -> str:
    """A copy of a LoRA adapter at `factor` of its strength (its alpha scaled; weights as they
    are): halfway between the base model and the trained one."""
    out = str(adapter).rstrip("/") + "_weak"
    shutil.copytree(adapter, out, dirs_exist_ok=True)
    scale_adapter(out, factor)
    return out


_DRIFT = {}


def drift_check(trainer, cfg):
    """(validation items, the base model's rows) for the drift check, scored once per process;
    None when cfg.sleep.drift_items is 0."""
    s = cfg.sleep
    if not s.drift_items:
        return None
    key = (cfg.model_id, s.drift_items, s.seed)
    if key not in _DRIFT:
        items = benchmark.load_mmlu(s.drift_items, s.seed, split="validation")
        base = benchmark.score(trainer.generator_with(None), items)
        _DRIFT[key] = (items, base["rows"])
        log(f"DRIFT CHECK: {len(items)} validation questions; base model "
            f"{base['correct']}/{base['total']} (report only, never used by the gate)")
    return _DRIFT[key]


def cap_replay(replay: list, facts: list, cap: int, text_of) -> list:
    """At most `cap` old examples, spread over `facts` (priority order): one example of each
    fact in turn, newest first, until the cap. Original order kept."""
    buckets = [[] for _ in facts]
    for i, e in enumerate(replay):
        t = text_of(e)
        for k, f in enumerate(facts):
            if from_line(f.value, t):
                buckets[k].append(i)
                break
    chosen = set()
    while len(chosen) < cap and any(buckets):
        for b in buckets:
            if b and len(chosen) < cap:
                chosen.add(b.pop())
    return [e for i, e in enumerate(replay) if i in chosen]


def holds(checks: list) -> bool:
    """[(share now, share at bedtime, cases)]: at most one case lost over all of them, and none when
    there are fewer than four."""
    now, bed = (sum(round((c[k] or 0) * c[2]) for c in checks) for k in (0, 1))
    return now >= bed - (1 if sum(n for *_, n in checks) >= 4 else 0)


def run_night(day_dir: str, out_dir: str, trainer, cfg: ModelConfig = DEFAULT,
              prior_memory: str = "", init_adapter=None, replay=None, expert_pool=None,
              memory: list = None, day: int = 0, tool_examples: list = None,
              behavior_probes: list = None, rules_known: dict = None) -> dict:
    """memory: long-term facts from earlier nights (longterm.Fact), or None for a single night.
    With it, the store is updated in out_dir/longterm.json, the old facts worth keeping are
    replayed as one more episode, and `replay` (old kept examples) keeps only the examples of
    the facts replayed tonight.
    tool_examples: today's tool calls that worked (toolpractice.examples), for the tool-use
    experiment. They join the distillation set with the old ones (kind "tool" in `replay`), and
    a held-out share gates it: the kept adapter must still make those calls.
    behavior_probes: today's requests (toolpractice.probes). Every kept adapter must act on them
    as the base model does (reply vs which tool) at least cfg.sleep.behavior_floor of the time.
    rules_known: how-to rules and contacts from earlier nights (out_dir/rules.json of the last
    one), for rule practice."""
    s = cfg.sleep
    os.makedirs(out_dir, exist_ok=True)
    episodes = load_day(day_dir)
    said_today = [l for e in episodes for l in rulepractice.whole_lines(e.text)]
    if not episodes:
        raise SystemExit(f"no episodes in {day_dir}")
    log(f"WAKE: {len(episodes)} episode(s) from {day_dir}")
    ended = [e for e in tool_examples or [] if e.get("kind") == "done"]     # toolpractice.finished
    at_day = next((e for e in tool_examples or [] if e.get("kind") == "head"), {})
    real_head = at_day.get("messages")
    if tool_examples is not None:
        tool_examples = [e for e in tool_examples if e.get("kind") not in ("done", "head")]
    old_tools = [e for e in (replay or []) if e.get("kind") == "tool"]
    replay = [e for e in (replay or []) if e.get("kind") != "tool"]
    old_rules = [e for e in old_tools if e.get("rule")]          # rulepractice.py
    old_tools = [e for e in old_tools if not e.get("rule")]
    if s.no_repeats and tool_examples:       # work done a second time is no lesson
        old_tools = toolpractice.once(old_tools)
        n_all = len(tool_examples) + len(ended)
        tool_examples, ended = toolpractice.once(tool_examples, old_tools), toolpractice.once(ended)
        log(f"TOOL PRACTICE: {n_all - len(tool_examples) - len(ended)} lesson(s) dropped: the same work done again")
    templates = toolpractice.reply_templates(old_tools + (tool_examples or []))
    reads = jobpractice.feeds(old_tools + (tool_examples or []))
    tool_train, tool_hold = toolpractice.split(tool_examples or [], s.tool_holdout_frac, s.seed)
    if s.same_step_cap:
        n_all = len(tool_train)
        tool_train = toolpractice.varied(tool_train, s.same_step_cap, s.notes_tool)
        log(f"TOOL PRACTICE: {n_all - len(tool_train)} of {n_all} left out as more of the same step")
    if s.tool_replay_cap:
        old_tools = old_tools[-s.tool_replay_cap:]
    tool_set = old_tools + tool_train
    if tool_examples is not None:
        log(f"TOOL PRACTICE: {len(tool_train)} of today's tool calls to learn, {len(tool_hold)} "
            f"held out, {len(old_tools)} from earlier nights")

    base_gen = trainer.generator_with(None)
    self_gen = trainer.generator_with(init_adapter)        # the agent at bedtime
    today_text = "\n".join(e.text for e in episodes)
    if memory is not None:
        if not (s.organize and cfg.organizer.method == "factlog"):
            raise ValueError("long-term memory needs the fact log organizer")
        # Old facts come back through the memory episode, and the old kept examples of the facts
        # still replayed come back too (below, once tonight's pick is known). Without them every
        # fresh adapter knew less than the agent at bedtime and the gate never passed again
        # (15-day run, night 2: bedtime recall 0.6, every candidate 0).
        if memory:
            episodes = [longterm.episode(memory)] + episodes

    # ORGANIZE: a memory organizer pass (organize.py overnight, or factlog.py line by line).
    # Each new fact replaces at most one earlier fact on the same thing; newest wins. No stale value reaches
    # the quiz, the dreams or the distillation.
    replaced, sheet = [], []
    if s.organize:
        org = cfg.organizer
        judge, micro = base_gen, s.micro_batch
        if org.model_id:                  # a separate, larger organizer; never trained
            from .backends import organizer_generator
            judge = organizer_generator(cfg, org)
            micro = org.micro_batch
        if org.method == "factlog":
            asked = []
            episodes, replaced = factlog(judge, episodes, micro, think=org.think_tokens,
                                         seed=longterm.MEMORY_ID if memory else None,
                                         sheet=sheet, trace=asked)
            _write_jsonl(os.path.join(out_dir, "factlog_replies.jsonl"),
                         [{"step": x["step"], "asked": x["prompt"][-700:], "reply": x["reply"]}
                          for x in asked])
        else:
            episodes, replaced = organize(judge, episodes, micro, think=org.think_tokens)
        _write_jsonl(os.path.join(out_dir, "organized.jsonl"), replaced)
        org_dir = os.path.join(out_dir, "organized")
        os.makedirs(org_dir, exist_ok=True)
        for e in episodes:
            with open(os.path.join(org_dir, f"{e.id}.md"), "w", encoding="utf-8") as f:
                f.write(e.text + "\n")
        kinds = {}
        for r in replaced:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        log("ORGANIZE: " + (", ".join(f"{v} {k}" for k, v in kinds.items()) or "nothing changed"))
    # HOW-TO RULES, in the user's own words: the old ones that still stand, and today's.
    first_id = episodes[-1].id
    old_howto, new_howto, contacts = [], [], {}
    old_prefs, new_prefs = [], []          # how the user wants things written, in their words
    if s.howto_practice and behavior_probes:
        known = rules_known or {}
        contacts = rulepractice.contacts("\n".join(said_today), known.get("contacts"))
        old_howto, gone = rulepractice.standing(base_gen, known.get("rules", []), said_today,
                                                s.micro_batch)
        new_howto = [l for _, l in rulepractice.howto_rules(
            base_gen, [(first_id, l) for l in dict.fromkeys(said_today)], s.micro_batch)
            if l not in old_howto]
        if s.preference_rules:
            old_prefs, gone_p = rulepractice.standing(base_gen, known.get("prefs", []), said_today,
                                                      s.micro_batch)
            new_prefs = [l for _, l in rulepractice.style_rules(base_gen, [
                (first_id, l) for l in dict.fromkeys(said_today)], s.micro_batch)
                if l not in old_prefs]
            gone = gone + gone_p
        with open(os.path.join(out_dir, "rules.json"), "w", encoding="utf-8") as f:
            json.dump({"rules": old_howto + new_howto, "prefs": old_prefs + new_prefs,
                       "contacts": contacts, "changed": gone}, f, indent=1, ensure_ascii=False)
        log(f"HOW-TO RULES: {len(new_howto)} new today, {len(old_howto)} from earlier days still "
            f"stand; PREFERENCES: {len(new_prefs)} new, {len(old_prefs)} still stand; "
            f"{len(gone)} changed")

    lt_report = None
    picked, missed_old = None, []
    if memory is not None:            # LONG-TERM: update the store, replay what matters
        store = longterm.update(memory, sheet, day, today_text)
        longterm.forget_context(store, [o.rsplit(": ", 1)[-1]
                                        for _, o, _ in changed_facts(replaced)])
        longterm.save(os.path.join(out_dir, "longterm.json"), store)
        old = [f for f in store if f.added < day]
        miss = longterm.missed(self_gen, old, s.micro_batch)
        miss = {store.index(f) for i, f in enumerate(old) if i in miss}
        picked, faded = longterm.pick(store, day, s.fade_days, s.memory_cap, miss)
        episodes = [e for e in episodes if e.id != longterm.MEMORY_ID]
        standing_now = list(dict.fromkeys(old_howto + old_prefs))
        if picked or standing_now:
            episodes = [longterm.episode(picked, context=True, rules=standing_now)] + episodes
        missed_old = [(longterm.MEMORY_ID, f"{f.topic}: {f.value}")
                      for f in picked if store.index(f) in miss]
        before = len(replay or [])
        stale = [o.rsplit(": ", 1)[-1] for _, o, _ in changed_facts(replaced)]
        text_of = lambda e: f"{e.get('prompt', '')} {e.get('completion', '')}"  # noqa: E731
        replay = [e for e in (replay or [])
                  if (any(from_line(f.value, text_of(e)) for f in picked)
                      or rulepractice.about_rule(e, [("", r) for r in standing_now]))
                  and not any(from_line(v, text_of(e)) for v in stale)]   # changed today
        matched = len(replay)
        if s.replay_cap and matched > s.replay_cap:
            replay = cap_replay(replay, picked, s.replay_cap, text_of)
        lt_report = {"facts": len(store), "new_today": len(store) - len(old),
                     "replay_examples": [before, len(replay)], "replay_matched": matched,
                     "used_today": sum(f.used == day for f in old), "missed": len(miss),
                     "replayed": len(picked), "faded": len(faded)}
        log(f"LONG-TERM: {lt_report['facts']} facts ({lt_report['new_today']} new today); "
            f"old: {lt_report['used_today']} used today, {lt_report['missed']} missed without "
            f"notes, {lt_report['replayed']} replayed, {lt_report['faded']} faded; "
            f"old examples kept {before} -> {len(replay)}"
            + (f" (capped from {matched})" if matched > len(replay) else ""))
    notes = rem.with_later(episodes)       # each episode sees what changed later that day

    # RULE PRACTICE: how-to rules used on new cases with the real tools, by the base model with
    # the notes open. The student learns the action without the notes.
    howto, rule_train, rule_hold, chat, unknown, note_hold = [], [], [], [], [], []
    job_ends, unknown_hold, rule_log = [], [], []
    prefs = ([(first_id, l) for l in new_prefs]
             + [(longterm.MEMORY_ID, l) for l in old_prefs])[:s.preference_rules]
    if new_howto or old_howto or prefs:
        # Today's rules first, then the old ones with the least practice so far.
        had = [normalize(e.get("rule", "")) for e in old_rules]
        # A wish about how emails are written is practised as an email, not as a rule.
        mail_wish = {l for _, l in prefs if rulepractice.about_mail(l)}
        howto = ([(first_id, l) for l in new_howto]
                 + [(longterm.MEMORY_ID, l) for l in sorted(
                     old_howto, key=lambda l: had.count(normalize(l)))])
        howto = [h for h in howto if h[1] not in mail_wish][:s.howto_rules]
        known_now = "\n".join([f"{n} <{a}>" for a, n in contacts.items()] + list(
            dict.fromkeys(old_howto + old_prefs)) + said_today)
        acted_on = {l for _, l in howto}         # a line can be both: practised once with the tools
        rule_train, rule_hold, rule_log = rulepractice.build(
            base_gen, [] if s.job_rules else howto, behavior_probes[0], known_now, cfg.tool_format,
            s.howto_practice, s.micro_batch,
            wishes=[p for p in prefs if p[1] not in acted_on], people=contacts)
        if s.job_rules:                        # the how-to rules as whole jobs, step by step
            jobs, job_hold, job_ends, job_log = jobpractice.build(
                base_gen, howto[:s.job_rules], behavior_probes[0], known_now, cfg.tool_format,
                templates, s.howto_practice, s.job_steps, s.micro_batch, contacts, reads)
            rule_train, rule_hold = jobs + rule_train, job_hold + rule_hold
            rule_log = job_log + rule_log
            done_ok = [r for r in job_log if r["fate"] in ("learned", "held out")]
            log(f"WHOLE JOBS: {len(done_ok)} of {len(job_log)} done right by the base model with the "
                f"notes open ({sum(r['steps'] for r in done_ok)} steps, "
                f"{sum(bool(r.get('arrived')) for r in done_ok)} arriving as a message it reads), on "
                f"{len({r['rule'] for r in done_ok})} of {len(howto[:s.job_rules])} rules -> "
                f"{len(jobs)} lessons, {len(job_hold)} jobs held out")
        _write_jsonl(os.path.join(out_dir, "rule_practice.jsonl"), rule_log)
        chat = rulepractice.told(base_gen, howto, behavior_probes[0],
                                 lambda rs: J.claims_action(base_gen, rs, s.micro_batch),
                                 s.micro_batch)
        if real_head and s.notes_tool:     # told at work, the base model writes these down
            n_told = len(chat)
            chat, note_train = toolpractice.note_practice(chat, tool_train + tool_hold,
                                                          s.notes_tool)
            tool_set = tool_set + note_train
            note_hold = toolpractice.note_moments(
                at_day.get("history") or [], at_day.get("system") or "", at_day.get("tools") or [],
                s.notes_tool, [e["prompt"] for e in tool_hold], cfg.tool_format)
            log(f"NOTES: {n_told - len(chat)} of {n_told} rules told were written down today -> "
                f"{len(note_train)} new to learn; check: {len(note_hold)} of today's own notes")
        if s.unknown_practice:
            near = [f"{x['topic']}: {x['value']}" for x in reversed(sheet)]
            unknown = rulepractice.not_told(base_gen, near, behavior_probes[0], "\n".join(
                f"{e.id}:\n{e.text}" for e in episodes), s.unknown_practice + s.unknown_hold, s.micro_batch)
            if s.unknown_hold:
                unknown, unknown_hold = rulepractice.hold_unknown(unknown, s.unknown_hold)
            _write_jsonl(os.path.join(out_dir, "not_told.jsonl"),
                         [dict({k: e[k] for k in ("near", "prompt", "completion")}, held=h)
                          for h, xs in ((False, unknown), (True, unknown_hold)) for e in xs])
            chat += unknown
            log(f"NOT TOLD: {len(unknown)} question(s) whose right answer is \"I don't have that\""
                + (f", {len(unknown_hold)} more held out" if s.unknown_hold else ""))
        old_rules = rulepractice.keep_old(old_rules, old_howto + new_howto + old_prefs + new_prefs,
                                          s.howto_replay_cap)
        log(f"RULE PRACTICE: {len(howto)} how-to rule(s), {len(prefs)} preference(s), {len(rule_log)} new "
            f"cases -> {len(rule_train)} to learn, {len(rule_hold)} held out; {len(old_rules)} from "
            f"earlier nights; {len(chat)} plain replies")
    else:
        old_rules = []
    mail_wishes = [l for l in old_prefs + new_prefs if rulepractice.about_mail(l)]
    if mail_wishes:                        # no lesson may teach an email the user does not want
        sets, n_new, n_out = [], 0, 0
        who_is_who = "\n".join([f"{n} <{a}>" for a, n in contacts.items()]
                               + [l for e in episodes for l in e.text.splitlines()])
        for xs in (tool_set, old_rules, rule_train):
            xs, a, b = rulepractice.in_voice(base_gen, xs, mail_wishes, cfg.tool_format,
                                             s.micro_batch, who_is_who)
            sets.append(xs)
            n_new, n_out = n_new + a, n_out + b
        tool_set, old_rules, rule_train = sets
        log(f"EMAIL WISHES: {len(mail_wishes)}; {n_new} practised email(s) rewritten to follow "
            f"them, {n_out} lesson(s) dropped")

    def wish_ok(item, reply):
        return rulepractice.shows_wish(base_gen, item, reply, mail_wishes)
    rule_set = old_rules + rule_train
    # The held-out cases are asked the way the agent is asked at work: its whole prompt, every tool.
    at_work = bool(s.real_setting and at_day.get("tools"))
    rule_test = [toolpractice.in_full(x, real_head) for x in rule_hold] if at_work else rule_hold
    if at_work:
        unknown_hold = [toolpractice.in_full(x, real_head) for x in unknown_hold]

    # FINISHING: the tool has replied and the job is done. The lesson is one short closing reply.
    done_train, done_hold = [], []
    if s.done_practice and (ended or templates):
        done_today, hold_today = toolpractice.split(ended, s.tool_holdout_frac, s.seed)
        style = cfg.tool_format
        step = lambda xs: [y for y in (toolpractice.after(x, templates, style)  # noqa: E731
                                       for x in xs) if y]
        # (A whole job brings its own ending: after one step of it, the job is not done.)
        steps = [e for e in rule_set if not e.get("job")]
        cases = rulepractice.keep_old(steps, [e["rule"] for e in steps],
                                      max(0, s.done_practice - len(done_today)))
        done_train = toolpractice.closings(base_gen, done_today[:s.done_practice] + step(cases))
        held_jobs = hold_today + step([e for e in rule_hold if not e.get("job")]) + job_ends
        if real_head:                      # checked under the agent's real prompt, all tools on offer
            held_jobs = [toolpractice.in_full(x, real_head) for x in held_jobs]
        done_hold = toolpractice.closings(base_gen, held_jobs)
        log(f"FINISHING: {len(done_train)} finished job(s) to learn, {len(done_hold)} held out "
            f"({len(ended)} from today's work, the rest from rule practice)")
    run_hold = []
    if s.run_check and at_work:
        run_hold = jobpractice.to_finish(rule_log, at_day.get("history") or [], real_head, s.run_check,
                                         s.notes_tool)

    # DEEP SLEEP: comprehension by the base model, every line covered; a share held out.
    probes = nrem.comprehend(base_gen, episodes, s)
    if s.organize and probes:         # every quiz answer must match the current notes
        ok = rem.supported(base_gen, [(p.episode_id, f"{p.question} {p.answer}") for p in probes],
                           episodes, s.micro_batch)
        dropped = len(probes) - sum(ok)
        probes = [p for p, k in zip(probes, ok) if k]
        log(f"DEEP SLEEP: {dropped} quiz answer(s) dropped as unsupported or out of date")
    train_p, hold_p = nrem.split_probes(probes, s.probe_holdout_frac, s.seed,
                                        s.probe_holdout_min, s.probe_holdout_max_frac)
    seen = {normalize(e.get("prompt", "")) for e in (replay or [])}
    fresh = [p for p in hold_p if normalize(p.question) not in seen]
    if fresh and len(fresh) < len(hold_p):  # a question already trained on is no test of it
        train_p += [p for p in hold_p if normalize(p.question) in seen]
        hold_p = fresh
    if s.holdout_reworded and hold_p:
        taught, hold_p = nrem.reword_holdout(
            base_gen, hold_p, seen | {normalize(p.question) for p in train_p}, s.micro_batch)
        train_p += taught
        log(f"DEEP SLEEP: {len(taught)} of {len(hold_p)} gate questions reworded, their facts "
            "taught in the original wording")
    changes = changed_facts(replaced)
    if s.change_probes and changes:   # the gate also asks for each replaced fact's newest value
        cp = [p for p in change_probes(changes)
              if normalize(p.question) not in {normalize(q.question) for q in hold_p}]
        hold_p = hold_p + cp
        log(f"DEEP SLEEP: +{len(cp)} gate question(s) on facts that changed today")
    held = {normalize(p.question) for p in hold_p}
    base_comp = nrem.comprehension_examples(train_p)
    log(f"DEEP SLEEP: {len(probes)} understandings ({len(train_p)} train / {len(hold_p)} held out)")
    comp_adapter = None
    if s.comprehend and base_comp:
        comp_adapter = trainer.train_lora(base_comp, os.path.join(out_dir, "comprehension0"))
        log(f"DEEP SLEEP: comprehension adapter {comp_adapter} (used only to dream)")

    reference = gate.reference_answers(base_gen)
    before = []
    best_recall = gate.recall_score(self_gen, hold_p, base_gen, samples=before)
    _append_jsonl(os.path.join(out_dir, "gate_samples.jsonl"),
                  [dict(r, adapter="before sleep") for r in before])
    report = {"model_id": cfg.model_id, "day": day_dir, "episodes": [e.id for e in episodes],
              "probes": len(probes), "holdout": len(hold_p), "recall_before": best_recall,
              "comprehension_adapter": comp_adapter, "rounds": [], "config": asdict(cfg),
              "longterm": lt_report}
    log(f"gate before sleep: recall {best_recall:.3f}")
    tool_before = None
    if tool_hold:
        tool_before = toolpractice.score(self_gen, tool_hold)
        report["tools"] = {"train": len(tool_train), "held": len(tool_hold),
                           "old": len(old_tools), "before": tool_before}
        log(f"gate before sleep: tool calls {tool_before:.3f}")

    rules_before, bed = None, []
    if howto or prefs:
        rules_before = toolpractice.score(self_gen, rule_test, also=wish_ok, samples=bed) if rule_test else None
        report["rule_practice"] = {"rules": [f for _, f in howto],
                                   "prefs": [f for _, f in prefs], "train": len(rule_train),
                                   "held": len(rule_hold), "old": len(old_rules),
                                   "before": rules_before}
        log(f"gate before sleep: how-to rules on new cases {rules_before}")
        _append_jsonl(os.path.join(out_dir, "gate_calls.jsonl"), [dict(x, adapter="before sleep") for x in bed])

    def tools_hold(adapter):
        """(ok, today's held-out calls, held-out rule cases): ok if the adapter does at most one
        case less, of both kinds together, than the agent at bedtime. They are a handful: asking
        for as many of each would throw a good night away over one unlucky answer."""
        g = trainer.generator_with(adapter)
        seen = []
        t = toolpractice.score(g, tool_hold, samples=seen) if tool_hold else None
        r = toolpractice.score(g, rule_test, also=wish_ok, samples=seen) if rule_test else None
        _append_jsonl(os.path.join(out_dir, "gate_calls.jsonl"), [dict(x, adapter=str(adapter)) for x in seen])
        return holds([(t, tool_before, len(tool_hold)), (r, rules_before, len(rule_test))]), t, r
    if done_hold:
        report["finishing"] = {"train": len(done_train), "held": len(done_hold),
                               "floor": s.stop_floor, "candidates": []}
        report["finishing"]["bedtime"] = toolpractice.stop_score(self_gen, done_hold)
        log(f"gate before sleep: stops when done {report['finishing']['bedtime']:.3f}")
    if run_hold:
        # Against the base model, not bedtime: an agent that already goes round is no measure.
        report["whole_jobs"] = {"held": len(run_hold), "candidates": [],
                                "base": jobpractice.finish_score(base_gen, run_hold, templates,
                                                                 cfg.tool_format, s.job_steps)}
        log(f"whole jobs brought to an end by the base model: {report['whole_jobs']['base']:.3f} "
            f"of {len(run_hold)}")
    if unknown_hold:
        report["not_known"] = {"train": len(unknown), "held": len(unknown_hold),
                               "floor": s.unknown_floor, "candidates": []}
        report["not_known"]["bedtime"] = rulepractice.unknown_score(self_gen, base_gen, unknown_hold,
                                                                    s.micro_batch)
        log(f"gate before sleep: makes nothing up {report['not_known']['bedtime']:.3f}")

    def fair(score, n, floor, bedtime):
        return toolpractice.passes(score, n, floor, bedtime) if s.one_slip else score >= floor
    no_claims = bool(s.drop_action_claims and (tool_examples or behavior_probes))
    behave, behave_ref = [], []
    if behavior_probes:
        ref = toolpractice.behavior_reference(base_gen, behavior_probes)
        keep = [i for i, r in enumerate(ref) if r[0] != "unknown"]   # base's own slips don't count
        behave, behave_ref = [behavior_probes[i] for i in keep], [ref[i] for i in keep]
        bed = toolpractice.behavior_score(self_gen, behave, behave_ref) if behave else None
        report["behavior"] = {"probes": len(behave), "floor": s.behavior_floor, "bedtime": bed,
                              "candidates": []}
        log(f"gate before sleep: behaviour {bed} on {len(behave)} of today's requests "
            f"(base model's own action = reference)")

    def behaves(adapter):
        """True if the adapter acts on today's requests as the base model does, often enough, and
        does not repeat a job that is done."""
        if done_hold:
            rows = []
            b = toolpractice.stop_score(trainer.generator_with(adapter), done_hold, samples=rows)
            _append_jsonl(os.path.join(out_dir, "gate_samples.jsonl"),
                          [dict(r, adapter=str(adapter)) for r in rows])
            ok = fair(b, len(done_hold), s.stop_floor, report["finishing"]["bedtime"])
            report["finishing"]["candidates"].append(
                {"adapter": str(adapter), "score": b, "kept": ok})
            log(f"stops when done: {b:.3f} (floor {s.stop_floor}) -> {'pass' if ok else 'FAIL'}")
            if not ok:
                return False
        if run_hold:
            rows = []
            b = jobpractice.finish_score(trainer.generator_with(adapter), run_hold, templates,
                                         cfg.tool_format, s.job_steps, rows)
            _append_jsonl(os.path.join(out_dir, "gate_samples.jsonl"),
                          [dict(r, adapter=str(adapter)) for r in rows])
            ok = round((report["whole_jobs"]["base"] - b) * len(run_hold)) <= int(s.one_slip)
            report["whole_jobs"]["candidates"].append({"adapter": str(adapter), "score": b, "kept": ok})
            log(f"whole jobs brought to an end: {b:.3f} (base model {report['whole_jobs']['base']:.3f}) -> {'pass' if ok else 'FAIL'}")
            if not ok:
                return False
        if note_hold:
            b = len(toolpractice.noted(trainer.generator_with(adapter), note_hold, s.notes_tool))
            ok = b >= s.notes_floor * len(note_hold)
            report.setdefault("notes", []).append({"adapter": str(adapter), "of": len(note_hold),
                                                   "wrote": b, "kept": ok})
            log(f"still writes notes: {b} of {len(note_hold)} -> "
                f"{'pass' if ok else 'FAIL'}")
            if not ok:
                return False
        if unknown_hold:
            rows = []
            b = rulepractice.unknown_score(trainer.generator_with(adapter), base_gen, unknown_hold,
                                           s.micro_batch, rows)
            _append_jsonl(os.path.join(out_dir, "gate_samples.jsonl"),
                          [dict(r, adapter=str(adapter)) for r in rows])
            ok = fair(b, len(unknown_hold), s.unknown_floor, report["not_known"]["bedtime"])
            report["not_known"]["candidates"].append(
                {"adapter": str(adapter), "score": b, "kept": ok})
            log(f"makes nothing up: {b:.3f} (floor {s.unknown_floor}) -> {'pass' if ok else 'FAIL'}")
            if not ok:
                return False
        if not behave:
            return True
        rows = []
        b = toolpractice.behavior_score(trainer.generator_with(adapter), behave, behave_ref,
                                        samples=rows)
        _append_jsonl(os.path.join(out_dir, "gate_samples.jsonl"),
                      [dict(r, adapter=str(adapter)) for r in rows])
        ok = fair(b, len(behave), s.behavior_floor, report["behavior"]["bedtime"])
        report["behavior"]["candidates"].append({"adapter": str(adapter), "score": b, "kept": ok})
        log(f"behaviour check: {b:.3f} (floor {s.behavior_floor}) -> {'pass' if ok else 'FAIL'}")
        return ok
    drift = drift_check(trainer, cfg)
    report["drift"] = {"items": len(drift[0]), "floor": s.drift_floor} if drift else None

    def judge_(adapter, best, strict=True):
        def score(a):
            r, k, ok, agree = _judge(trainer, a, hold_p, reference, best, s.retention_floor,
                                     base_gen, strict, drift, s.drift_floor, s.accept_ties,
                                     os.path.join(out_dir, "gate_samples.jsonl"))
            return r, k, ok and behaves(a), agree
        recall, ret, ok, agree = score(adapter)
        # Learned some of the facts but moved too far from the base model (retention, drift or
        # behaviour): the same adapter at half strength goes through the same whole gate, once.
        if (not ok and recall > best and s.weaken_on_drift
                and os.path.exists(os.path.join(str(adapter), "adapter_config.json"))):
            weak = weaken(adapter, min(1.0, s.weaken_on_drift / cfg.train.strength))
            r2, ret2, ok2, agree2 = score(weak)
            report.setdefault("weakened", []).append(
                {"adapter": str(adapter), "full": [recall, ret, agree],
                 "weak": [r2, ret2, agree2], "passed": ok2})
            log(f"half strength: recall {recall} -> {r2}, retention {ret} -> {ret2}, "
                f"drift {agree} -> {agree2} -> {'pass' if ok2 else 'FAIL'}")
            if ok2:                 # the callers keep the original path: make it the weak one
                shutil.copyfile(os.path.join(weak, "adapter_config.json"),
                                os.path.join(str(adapter), "adapter_config.json"))
                recall, ret, ok, agree = r2, ret2, ok2, agree2
        return recall, ret, ok, agree

    # Self-rehearsal: the base model's own general answers go into every task adapter's
    # training set (not the comprehension adapter, not kept.jsonl).
    rehearsal = rehearse.examples(base_gen, s.rehearse) if s.rehearse else []
    if rehearsal:
        log(f"REHEARSAL: {len(rehearsal)} general answers by the base model in every task set")

    def train(examples, name):
        return trainer.train_lora(examples + rehearsal, os.path.join(out_dir, name))

    replay = list(replay or [])
    # NREM consolidation: the self-quiz pairs persist in the task adapter (gated like a round).
    quiz_ex = base_comp if s.nrem_consolidate else []
    best_adapter = init_adapter
    skip_nrem = bool(s.dream and (not s.nrem_candidate or s.nrem_candidate_max_replay
                                  and len(replay) >= s.nrem_candidate_max_replay))
    if quiz_ex and skip_nrem:
        report["nrem"] = {"examples": len(replay) + len(quiz_ex), "skipped": True, "kept": False}
        log(f"NREM CONSOLIDATION: candidate skipped ({len(replay)} old examples); the quiz pairs "
            "go into every dream round")
    elif quiz_ex:
        if comp_adapter and not replay and not rehearsal:   # same examples as comprehension
            cand = comp_adapter
        else:
            cand = train(replay + quiz_ex, "nrem")
        row = {"examples": len(replay) + len(quiz_ex), "recall": None, "retention": None,
               "drift": None, "kept": False}
        if cand is not None:
            row["recall"], row["retention"], row["kept"], row["drift"] = judge_(cand, best_recall)
        if row["kept"]:
            best_recall, best_adapter = row["recall"], cand
        report["nrem"] = row
        log(f"NREM CONSOLIDATION: {row['examples']} examples; recall {row['recall']}, "
            f"retention {row['retention']}, drift {row['drift']} -> "
            + ("KEEP" if row["kept"] else "skip"))

    known = {normalize(e.get("prompt", "")) for e in replay} | held
    pool = expert_pool if expert_pool is not None else ExpertPool(p_random=s.expert_p_random)
    sel_rng = random.Random(42)
    learned = []
    replay_comp, cycle_landed = [], []
    max_rounds, cycles = max(1, s.rounds), max(1, s.sleep_cycles)
    cycle = r_in = 0
    if not s.dream:
        log("REM: off (no-dreaming arm)")
    dream_lines = None
    if s.dream:
        dream_lines = rem.fact_lines(base_gen, episodes, s.micro_batch)
        n_all = sum(len([l for l in e.text.splitlines() if l.strip()]) for e in episodes)
        log(f"REM: dreaming on {sum(map(len, dream_lines.values()))} of {n_all} lines "
            "(small talk dropped)")
    while s.dream and cycle < cycles:
        rnd = cycle * max_rounds + r_in
        if r_in == 0 and cycle > 0:                       # RE-SLEEP on the cycle's findings
            new = [x for x in nrem.findings_to_replay(cycle_landed) if x not in replay_comp]
            replay_comp += new
            cycle_landed = []
            log(f"RE-SLEEP cycle {cycle + 1}/{cycles}: +{len(new)} finding(s), "
                f"{len(replay_comp)} total")
            if base_comp:
                try:
                    comp_adapter = trainer.train_lora(
                        base_comp + replay_comp, os.path.join(out_dir, f"comprehension{cycle}"))
                except Exception as e:
                    log(f"re-sleep consolidation skipped ({type(e).__name__}: {e})")

        current = trainer.generator_with(best_adapter)    # task model: writes self-edits
        dream_gen = trainer.generator_with(comp_adapter if comp_adapter else best_adapter)
        dreamt = rem.dream(dream_gen, episodes, s, rnd, pool, prior_memory,
                           lines=dream_lines)
        dreams = [d for d in dreamt if normalize(d.request) not in held]  # never a gate question
        edits = rem.write_responses(current, dreams, episodes, s)
        grounded = rem.ground_filter(base_gen, edits, episodes, s.micro_batch)
        told = rem.drop_claims(base_gen, grounded, s.micro_batch) if no_claims else None
        real = rem.drop_gate_questions(base_gen, grounded if told is None else told, hold_p,
                                       s.micro_batch)
        novel = rem.novel_filter(current, real, known, base_gen, s.micro_batch)
        chosen = rem.select(current, novel, s.keep_per_round, s.random_keep, sel_rng)
        _append_jsonl(os.path.join(out_dir, "dreams.jsonl"),
                      [dict(r, round=rnd) for r in
                       rem.dream_log(dreamt, dreams, edits, grounded, real, novel, chosen, told)])

        row = {"round": rnd, "cycle": cycle, "dreams": len(dreams), "real": len(real),
               "novel": len(novel), "selected": len(chosen), "examples": 0,
               "recall": None, "retention": None, "drift": None, "kept": False}
        cand = None
        if chosen and s.rem_candidate:
            examples = replay + quiz_ex + [d.example() for d in learned + chosen]
            row["examples"] = len(examples)
            cand = train(examples, f"round{rnd}")
        if cand is not None:
            row["recall"], row["retention"], row["kept"], row["drift"] = judge_(cand, best_recall)
        report["rounds"].append(row)
        log(f"REM round {rnd}: {len(dreams)} dreams, {len(real)} real, {len(novel)} novel, "
            f"{len(chosen)} selected; recall {row['recall']} (best {best_recall:.3f}), "
            f"retention {row['retention']}, drift {row['drift']} -> "
            + ("KEEP" if row["kept"] else "REVERT, plateau" if s.rem_candidate
               else "into the main training"))
        cycle_landed += novel
        if row["kept"]:
            best_recall, best_adapter = row["recall"], cand
            learned += chosen
            known |= {normalize(d.request) for d in chosen}
        elif not s.rem_candidate:              # straight into the main training below
            learned += chosen
            known |= {normalize(d.request) for d in chosen}
        if row["kept"] and r_in + 1 < max_rounds:
            r_in += 1
        else:
            r_in, cycle = 0, cycle + 1

    slept_ex = quiz_ex if best_adapter != init_adapter else []
    final_examples = replay + slept_ex + [d.example() for d in learned]
    # Upward distillation (orig consolidate_fn): the dreamed model with the notes open teaches
    # a fresh student without them; kept only if it holds recall and retention.
    # Also when no round was kept (distill_always): night 2 of the 15-day run ended at a REM
    # round with retention 0.875 and never reached this step, so it learned nothing that day.
    # The distilled adapter still has to pass the same gate.
    if s.consolidate and (best_adapter != init_adapter or s.distill_always):
        items = ([(p.episode_id, p.question) for p in train_p]
                 + [(d.episode_id, d.request) for d in learned])
        practice = [(e, q) for e, q in change_requests(base_gen, changes, s.change_practice,
                                                       s.micro_batch)
                    if normalize(q) not in held]
        if practice:
            log(f"UPWARD DISTILLATION: +{len(practice)} request(s) practising "
                f"{len(changes)} changed fact(s)")
        recall_req = rule_req = []
        if s.recall_practice and missed_old:
            facts = missed_old[:s.recall_practice_facts]
            recall_req = [(e, q) for e, q in practice_requests(
                base_gen, facts, RECALL_PROMPT, s.recall_practice, s.micro_batch)
                if normalize(q) not in held]
            log(f"UPWARD DISTILLATION: +{len(recall_req)} task(s) on {len(facts)} old fact(s) "
                "missed at bedtime")
        rule_facts = []
        if s.rule_practice and sheet:
            keep = ({(normalize(f.topic), normalize(f.value)) for f in picked}
                    if picked is not None else set())
            cands, seen_f = [], set()
            for x in sheet:
                key = (normalize(x["topic"]), normalize(x["value"]))
                if key in seen_f or (x["episode"] == longterm.MEMORY_ID and key not in keep):
                    continue
                seen_f.add(key)
                cands.append((x["episode"], f"{x['topic']}: {x['value']}"))
            cands = [c for c in cands if c[0] in notes]
            # A how-to rule is practised as an action, not as text.
            acted = [c for c in cands if rulepractice.about_rule({"prompt": c[1]}, howto + prefs)]
            rule_facts = rules(base_gen, [c for c in cands if c not in acted],
                               s.micro_batch)[:s.rule_practice_facts]
            rule_req = [(e, q) for e, q in practice_requests(
                base_gen, rule_facts, PREFERENCE_PROMPT, s.rule_practice, s.micro_batch)
                if normalize(q) not in held]
            log(f"UPWARD DISTILLATION: +{len(rule_req)} task(s) on {len(rule_facts)} standing "
                "rule(s)/preference(s)")
        report["practice"] = {"changed": len(practice), "missed_facts": len(missed_old),
                              "recall": len(recall_req), "rules": [f for _, f in rule_facts],
                              "rule_tasks": len(rule_req)}
        items += practice + recall_req + rule_req
        pref_req = {}                      # request -> the preference it practises
        for f in prefs:
            if f[0] in notes:
                pref_req.update({normalize(q): (f[1], e, q) for e, q in practice_requests(
                    base_gen, [f], PREFERENCE_PROMPT, s.preference_practice, s.micro_batch)
                    if normalize(q) not in held})
        # Both kinds of facts get about as many questions: what the business is, how it works.
        if howto:
            topical = [{"prompt": p.question, "completion": p.answer} for p in train_p]
            n_how = sum(rulepractice.about_rule(x, howto) for x in topical)
            short = (len(topical) - n_how) - n_how
            per = min(4, max(0, -(-short // len(howto))))
            asked = [(e, q) for e, q in practice_requests(
                base_gen, [h for h in howto if h[0] in notes], rulepractice.ASK_PROMPT, per,
                s.micro_batch) if normalize(q) not in held]
            items += asked
            report["rule_practice"].update(quiz_business=len(topical) - n_how, quiz_howto=n_how,
                                           extra_howto_questions=len(asked))
            log(f"UPWARD DISTILLATION: quiz has {len(topical) - n_how} business and {n_how} how-to "
                f"question(s); +{len(asked)} how-to question(s)")
        # Teacher: the BASE model with the notes open, so the student keeps the agent's own
        # voice (run 9: the dreamed adapter as teacher passed on its one-line quiz voice).
        def teach(its):
            # Everything remembered may have changed today: then no old notes are left, and what
            # replaced them is in today's.
            its = [(e if e in notes else first_id, q) for e, q in its]
            out = distill_examples(base_gen, its, notes, s.micro_batch,
                                   s.response_max_new_tokens)
            if s.organize and out:   # the teacher can still write an old value: check it
                ok = rem.supported(base_gen, [(d["episode"], f"{d['prompt']} {d['completion']}")
                                              for d in out], episodes, s.micro_batch)
                log(f"UPWARD DISTILLATION: {len(out) - sum(ok)} answer(s) dropped as "
                    "unsupported or out of date")
                out = [d for d, k in zip(out, ok) if k]
            if no_claims and out:    # "I've set the reminder" teaches saying, not doing
                said = J.claims_action(base_gen, [d["completion"] for d in out], s.micro_batch)
                log(f"UPWARD DISTILLATION: {sum(said)} answer(s) dropped for claiming an action")
                out = [d for d, c in zip(out, said) if not c]
            return out
        distilled = teach(items)
        if pref_req:
            asked = [x for x in pref_req.values()
                     if normalize(x[2]) not in {normalize(d["prompt"]) for d in distilled}]
            said = rulepractice.in_manner(base_gen, [(f, q) for f, _, q in asked],
                                          [f for _, f in prefs], s.micro_batch,
                                          s.response_max_new_tokens)
            mine = [(f, e, q, a) for (f, e, q), a in zip(asked, said) if a]
            ok = rulepractice.follows(base_gen, [(f, q, a) for f, _, q, a in mine], s.micro_batch)
            acts = (J.claims_action(base_gen, [a for *_, a in mine], s.micro_batch)
                    if no_claims and mine else [False] * len(mine))
            kept = [x for x, k, c in zip(mine, ok, acts) if k and not c]
            distilled += [{"system": MEMORY_SYSTEM, "prompt": q, "completion": a, "source": "distill",
                           "episode": e}
                          for _, e, q, a in kept]
            report["rule_practice"].update(pref_tasks=len(asked), pref_kept=len(kept))
            log(f"UPWARD DISTILLATION: {len(kept)} of {len(asked)} answer(s) practising a "
                "preference follow it; the rest dropped")
        # A fact whose answer was dropped above is taught with its own checked quiz answer: v7's
        # night 1 lost 22 of 40 answers here, and recall fell from 8 of 8 to 2 of 8.
        have = {normalize(d["prompt"]) for d in distilled}
        lost = [x for x in base_comp if normalize(x["prompt"]) not in have]
        if lost and no_claims:
            said = J.claims_action(base_gen, [x["completion"] for x in lost], s.micro_batch)
            lost = [x for x, c in zip(lost, said) if not c]
        if lost:
            log(f"UPWARD DISTILLATION: +{len(lost)} quiz answer(s) for facts whose answer was dropped")
            distilled += lost
        here = []
        if howto or prefs:
            # At least as many known answers as "I don't have that": never only the second kind.
            here = rulepractice.answers_here(
                distilled, behavior_probes[0], howto + prefs,
                max(len(tool_set) + len(rule_set) - len(chat), len(unknown)), s.seed)
            chat += here
        endings = [dict(e, kind="chat") for e in done_train]      # not kept: made fresh each night
        # The way out of a circle: endings and next steps, once more after the last step was repeated.
        after = [e for e in reversed(rule_set) if e.get("job") and e["messages"][-1]["role"] == "tool"]
        closes = [e for e in after if not toolpractice.calls_of(e["completion"])]
        closes = [e for pair in itertools.zip_longest(closes, endings) for e in pair if e]
        goes_on = [e for e in after + tool_set[::-1] if toolpractice.calls_of(e["completion"])
                   and e["messages"][-1]["role"] == "tool"]
        third = s.stuck_practice // 3
        stuck = [toolpractice.twice(e) for e in closes[:s.stuck_practice - third] + goes_on[:third]]
        if stuck:
            log(f"FINISHING: +{len(stuck)} lesson(s) that start after a step was done twice")
        tools_in, rules_in, chat_in = tool_set, rule_set, chat
        if at_work:                        # what is kept for later nights stays short
            third = s.real_setting // 3    # questions not told, questions told, rules
            some = unknown[:third] + here[:third]
            some += rulepractice.keep_old(rule_set, [e["rule"] for e in rule_set],
                                          max(0, s.real_setting - len(some)))
            # Its own note-taking, on top: with plain replies alone in this setting, v10's agent
            # stopped writing down what it was told on the day after its first night.
            noting = [e for e in tool_set if toolpractice.notes(e["completion"], s.notes_tool)]
            some += noting[-(s.real_setting // 4):]
            moved = {id(e): toolpractice.in_setting(e, at_day["system"], at_day["tools"],
                                                    s.real_setting_chars, s.seed + i,
                                                    cfg.tool_format) for i, e in enumerate(some)}
            also = unknown[third:third + s.unknown_real]
            moved.update({id(e): toolpractice.in_setting(
                e, at_day["system"], at_day["tools"], s.real_setting_chars, s.seed + len(some) + i,
                cfg.tool_format) for i, e in enumerate(also)})
            shown = [e for pair in itertools.zip_longest(closes, stuck) for e in pair if e][:s.end_real]
            moved.update({id(e): toolpractice.in_setting(
                e, at_day["system"], at_day["tools"], s.real_setting_chars, s.seed + 1000 + i,
                cfg.tool_format) for i, e in enumerate(shown)})
            endings = [moved.get(id(e), e) for e in endings]
            stuck = [moved.get(id(e), e) for e in stuck]
            tools_in = [moved.get(id(e), e) for e in tool_set]
            rules_in = [moved.get(id(e), e) for e in rule_set]
            chat_in = [moved.get(id(e), e) for e in chat]
            log(f"REAL SETTING: {len(moved)} practice case(s) under the agent's own prompt, "
                f"{len(noting[-(s.real_setting // 4):])} of them writing a note")
        cons_examples = replay + distilled + tools_in + rules_in + chat_in + endings + stuck
        cons = train(cons_examples, "consolidated")
        entry = {"examples": len(cons_examples), "recall": None, "retention": None,
                 "drift": None, "kept": False, "tool_examples": len(tool_set),
                 "rule_examples": len(rule_set), "plain_under_tools": len(chat),
                 "finished_jobs": len(endings), "after_a_repeat": len(stuck)}
        if cons is not None:
            entry["recall"], entry["retention"], entry["kept"], entry["drift"] = judge_(
                cons, best_recall, strict=False)
            if tool_hold or rule_hold:           # scored on a rejected one too, for the report
                ok_t, entry["tools"], entry["rules"] = tools_hold(cons)
                entry["kept"] = entry["kept"] and ok_t
                log(f"held-out calls {entry['tools']} (bedtime {tool_before}), how-to rules on new "
                    f"cases {entry['rules']} (bedtime {rules_before})")
        if entry["kept"]:
            best_recall, best_adapter, final_examples = entry["recall"], cons, cons_examples
            pool.add(cons)                                 # a learned expert for later dreams
        report["consolidation"] = entry
        log(f"UPWARD DISTILLATION: {len(distilled)} distilled; recall {entry['recall']}, "
            f"retention {entry['retention']}, drift {entry['drift']} -> "
            + ("KEEP" if entry["kept"] else "skip"))
        # The gate has judged this recipe on the held-out quiz. Now learn those facts too:
        # the same recipe on every quiz question (run 9 never trained a quarter of the day's
        # facts, among them the late fee, the billing owner and the release sign-off).
        if entry["kept"] and s.train_on_holdout and hold_p:
            extra = teach([(p.episode_id, p.question) for p in hold_p])
            full = cons_examples + extra
            fin = train(full, "consolidated_all")
            if fin is not None:
                # Recall is not judged (it has now trained on the held-out quiz); retention and
                # drift are: this adapter is the one the agent wakes up with. (The held-out tool
                # calls stay held out: they still gate it.)
                _, ret, ok, agree = judge_(fin, 0.0, strict=False)
                if ok and (tool_hold or rule_hold):
                    ok, *report["consolidation"]["all_tools"] = tools_hold(fin)
                report["consolidation"]["all"] = {"examples": len(full), "retention": ret,
                                                  "drift": agree, "kept": ok}
                if ok:
                    best_adapter, final_examples = fin, full
                    report["consolidation"]["all_examples"] = len(full)
                log(f"UPWARD DISTILLATION: retrained on all {len(full)} examples "
                    f"(+{len(extra)} held-out questions); retention {ret}, drift {agree} -> "
                    + ("KEEP" if ok else "skip, keeping the gated one"))

    report["recall_after"] = best_recall
    report["slept"] = best_adapter != init_adapter
    if report["slept"]:
        final = os.path.join(out_dir, "adapter")
        if os.path.isdir(str(best_adapter)):
            shutil.copytree(best_adapter, final, dirs_exist_ok=True)
            report["adapter"] = final
        else:                              # nothing on disk to copy: report what was trained
            report["adapter"] = best_adapter
        final_examples = [e for e in final_examples if e.get("kind") not in ("tool", "chat")]
        _write_jsonl(os.path.join(out_dir, "kept.jsonl"),
                     final_examples + tool_set + tool_hold + rule_set + rule_hold)
    else:
        report["adapter"] = init_adapter
        # Tool examples carry over even on a night with no sleep (they are not about facts).
        _write_jsonl(os.path.join(out_dir, "kept.jsonl"), replay + tool_set + tool_hold + rule_set + rule_hold)
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    log(f"night done: recall {report['recall_before']:.3f} -> {best_recall:.3f}, "
        f"adapter {report['adapter']}")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--day", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--memory", help="long-term memory file (e.g. MEMORY.md) for dreams")
    ap.add_argument("--init-adapter")
    ap.add_argument("--replay", help="kept.jsonl from the previous night")
    ap.add_argument("--rounds", type=int, help="cap on REM rounds (default: config)")
    ap.add_argument("--dreams", type=int, help="dreams per round (default: config)")
    ap.add_argument("--keep", type=int, help="dreams kept per round (default: config)")
    a = ap.parse_args(argv)
    from dataclasses import replace
    from .backends import HFTrainer, preflight
    over = {k: v for k, v in (("rounds", a.rounds), ("dreams_per_round", a.dreams),
                              ("keep_per_round", a.keep)) if v is not None}
    cfg = replace(DEFAULT, sleep=replace(DEFAULT.sleep, **over)) if over else DEFAULT
    preflight(cfg)
    memory = open(a.memory, encoding="utf-8").read() if a.memory else ""
    run_night(a.day, a.out, HFTrainer(cfg), cfg, memory, a.init_adapter, _read_jsonl(a.replay))


if __name__ == "__main__":
    main()
