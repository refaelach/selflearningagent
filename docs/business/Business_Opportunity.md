## Problem Definition

Organizations are investing heavily in AI to reduce the cost of work.
Yet AI remains dependent on the very workforce it was expected to
replace.

Human supervision limits scalability, while fragmented productivity
gains make it difficult for organizations to capture the economic value
AI creates.

Much of that supervision comes from forgetting. Today’s AI does not
learn the organization it works in. Each session starts from zero, so
people keep re-briefing it, correcting it and checking its work, and
that cost does not go down over time.

As a result, even when AI succeeds technically, it can fail
economically.

## Why Now

**AI is becoming a recurring expense. Its economic return remains
uncertain.**

Four shifts are converging.

- **Economic pressure.** Organizations are adding AI to their budgets
  > while retaining much of their existing payroll. Individual
  > productivity gains don't automatically translate into business
  > savings.

- **The supervision bottleneck.** AI still depends heavily on humans to
  > initiate, coordinate, monitor and validate its work. This limits the
  > economic value of automation.

- **Technological maturity.** Advances in reasoning, tool use, memory
  > and autonomous execution make it increasingly feasible for AI to
  > take responsibility for entire operational workflows.

- **Learning on the job.** New research shows a model can turn a day’s
  > experience into lasting knowledge in its own weights during an
  > offline “sleep” phase, much as people consolidate memory overnight.
  > An AI employee can now get better at its job over weeks and months,
  > not only within one conversation.

Meanwhile, businesses continue to struggle with hiring, training,
managing and retaining employees in different roles.

**Our thesis is that the next wave of AI adoption will be driven by
workforce economics.** Companies will increasingly evaluate AI against
the cost and performance of hiring someone to do the job.

## **Vision**

**We believe AI will fully replace human employees in specific
operational roles.**

We envision organizations where humans and AI employees work alongside
each other, each occupying distinct positions with defined
responsibilities, authority and accountability.

Entire categories of operational work will eventually be performed
autonomously by AI, eliminating the need to recruit, train and manage
human employees for those positions.

Companies will be able to scale their operations without proportionally
scaling their headcount.

## **Proposed Solution**

**A horizontal AI workforce platform that enables organizations to
create, onboard, manage and scale autonomous AI employees.**

The platform will enable organizations to fill specific operational
positions with AI employees capable of independently fulfilling the
responsibilities of an entire role.

AI employees will be onboarded just like human employees. They will
receive their own organizational identity, accounts, permissions,
credentials, tools, responsibilities and reporting structure. Annotation
1

Throughout their employment, AI employees will accumulate knowledge,
develop expertise, build working relationships and learn from their
experiences and managerial feedback.

This happens through a nightly sleep cycle. During the day the AI
employee works and takes notes. At night it reviews the day, works out
what changed (a new contact, a moved deadline, a new rule), quizzes
itself and trains on what matters. Knowledge it stops using fades, as in
human memory. New learning is kept only if the employee passes a
self-check, so it does not lose its general skills.

Each employee’s learning is stored in a small, private add-on to an open
model. One server can run many AI employees from many organizations,
each with its own add-on.

### **Core product principles**

- **Role-based** — Each employee occupies a defined position within the
  > organization.

- **Autonomous** — Independently identifies, prioritizes, executes and
  > follows through on responsibilities.

- **Individual** — Each employee maintains its own identity, memory,
  > experience and evolving capabilities.

- **Embedded** — Operates within the organization's existing systems,
  > communication channels and hierarchy.

- **Continuously developing** — Improves through experience, training
  > and feedback.

- **Accountable** — Operates within defined authority and is evaluated
  > against measurable business outcomes.

The platform will support both organizations employing AI workers
directly and third parties building specialized AI workforce offerings.

##  

## **Why We Win**

- **Compounding knowledge.** Every night the AI employee learns more of
  > its organization’s work. After months it knows things that a new
  > competitor, or a general-purpose frontier model, does not. Replacing
  > it means starting over. This is our moat, and it grows the longer a
  > customer stays.

- **Private by design.** It runs on open models that we or the customer
  > host, so company data does not need to go to a third-party AI
  > provider.

- **Workforce economics.** The benchmark is the cost of a hire, not an
  > AI usage bill. Because one shared server runs many AI employees,
  > cost per employee falls as we grow.

## **Early Evidence**

We have built a working prototype: an AI agent on a small, open
8-billion-parameter model with the nightly sleep cycle, tested on
simulated office workdays.

- **One night of sleep helps.** After one workday and one night, the
  > agent that slept beat the same agent without sleep on a 60-task exam
  > about that day. Pooled over two separate workdays, the result was
  > statistically significant (p = 0.023), against a pass rule set
  > before the runs.

- **No loss of general skill.** Scores on a set of general tasks were
  > unchanged after sleep.

- **In progress.** A 15-day test of whether the gains keep building over
  > two weeks of work, with a broad general-knowledge check every night.

- **Not yet tested.** The pilot capabilities below. So far we have shown
  > that the agent learns from its work and keeps up when facts change.

## **PoC and MVP Plan**

**Can a manager assign a recurring responsibility once and trust an AI
employee to see it through without daily supervision?**

We’ll pilot the AI Administrative Coordinator role with staffing
agencies that recruit construction workers from abroad. We’ll ask office
managers which tasks require the most follow-up, then select one
recurring responsibility and agree on what counts as done.

### **Proof of concept**

The coordinator will have its own identity, accounts and permissions.
Its manager will define who it can contact, which actions it can take
and when to escalate. The coordinator will act on explicit requests,
commitments, deadlines and recurring schedules.

Suppose a client promises on WhatsApp to send a signed form by Friday.
The coordinator records the commitment. If the form arrives by email on
Thursday, it checks for a signature, files the form and cancels the
reminder. If the form is missing or unsigned at the deadline, it follows
up with the client and keeps the task open.

### **Six capabilities to test**

- **Organizational awareness** — Identify who owns each task, who can
  > approve it and who should handle an exception.

- **Communication** — Read and respond to email and WhatsApp messages,
  > keeping related conversations together.

- **Administration** — Fill in forms, prepare documents, update records
  > and maintain a task list for each employee.

- **Prioritization** — Use deadlines, prior commitments and the
  > manager’s rules to decide what needs attention first.

- **Follow-through** — Notify owners, check progress, escalate delays
  > and verify completion before closing a task.

- **Learning on the job** — Remember what happened, keep up when facts
  > change and need less correction each week, without being re-briefed.

### **From proof of concept to MVP**

We’ll measure how often the coordinator completes a case without staff
intervention. We’ll compare errors, missed deadlines and cost per
completed case against the current process, including the cost of AI,
supervision and rework.

We’ll track this rate week by week. If the coordinator learns on the
job, staff intervention should fall over time, and cost per case with
it.

If the pilot lowers cost per case while maintaining accuracy and
timeliness, we’ll build a minimum viable product (MVP) that lets
managers onboard the coordinator, assign recurring duties and review
exceptions. We’ll defer site operations, discovery of new
responsibilities and independent changes to the manager’s priorities.
