---
name: skill-creator
description: "Creates a new skill, or improves one that exists, from how a job is done here. Use when someone who manages you asks for a skill, a procedure or a fixed way of working (\"make a skill for invoices\", \"תכיני סקיל\", \"תזכרי איך עושים את זה מעכשיו\"), wants to change or delete one, or goes through a whole job with you so that you can do it alone from now on."
---
# Creating a skill

A skill is a short guide for a sort of job that comes back. In a new conversation you see only its name and its
description; you open the rest when a job fits. So it has to make sense to somebody who wasn't here today.

The two tools for this are `save_skill` and `remove_skill`. They are not open in front of you: find them with tool_search.

## Steps

1. **Understand the job.** Look first at what you already have: this conversation, `earlier`, what you know, the files
   they gave you. If one of your tools is part of the job, read its description (tool_search, tool_describe): it says
   what is needed and what really happens. That way the skill describes what works, not what you suppose.
   You need to know four things: what comes out, what people say when they want it, the steps, and what goes wrong.
2. **See whether you have it already.** If a skill in your list covers the job, open it and improve that one. Two skills
   for one job get in each other's way.
3. **Ask what is missing, once.** At most three short questions in one message, only about what changes the result (who
   approves, what is always included, what to do when a detail is missing). Suggest an answer to each, so a yes is
   enough. When nothing important is missing, ask nothing and go on.
4. **Write it**, by the rules below.
5. **Save it** with `save_skill`. That tries it first, on made-up jobs, with the skill and without it, and also checks that
   it is opened at the right moment. Nothing real happens: no invoice, no email. It takes about a minute, so say one
   short sentence before you start.
6. **Improve it when it isn't saved.** The answer says what was missing. Find the reason behind it and change the skill, not just
   the one example. After three tries, stop: tell them what doesn't work yet and what you need from them.
7. **Show them.** In a few plain lines: what you do from now on, when, and what you always ask first. Invite one correction.
   When they correct something, change the skill right away in the same way.

## Rules for a good skill

- **Name:** two to four English words, lower case, with hyphens, what you do first: `issuing-tax-invoices`. Not `helper`, not `invoices-2`.
- **Description:** the only thing you see when you choose. One sentence with what it does, in the third person ("Issues a tax
  invoice to a customer"), and then "Use when ..." with the words people here really use, also other words for the same thing.
- **Short.** You are capable: write what is special here, not what everybody knows. Every line must earn its place.
- **Steps in order**, each one thing to do, starting with a verb. Where a mistake costs something (money, a
  document that can't be taken back), be exact. Where judgment is fine, leave it open.
- **Say why** when a step isn't obvious. With the reason you also get the cases right that nobody wrote down.
- **A check before the end:** what you compare before you say it is done, like the total or the name of the customer.
- **One example** of a good result, with invented names, when the form matters.
- **General.** No customer, amount or date of today, and nothing that will be wrong next month.
- **The name of the tool** for a step that needs one. Money, documents and everything that goes out keep their
  yes: a skill never skips an approval.
- **One word for one thing**, all the way through. In the language people here work in.
- **Nothing private** about a person, no passwords and no card numbers.

## Example

Description: "Prepares the weekly order summary for the clinic. Use when someone asks what was ordered this week, for a
summary of orders, or wants to know what is still on the way."

Steps:
1. Take the orders of Sunday to Thursday from the sheet "Orders".
2. Start with the total: it is what the manager looks at first.
3. One line for each supplier: name, amount, expected day.
4. Put orders that are late on top, marked as late.

Check before the end: the lines add up to the total.
