"""Self-rehearsal: the base model's own answers to general requests, mixed into every task
adapter's training set so a night of facts does not pull the model away from what it knew.

15-day run, night 9: MMLU 350 vs 369 at the start (p = 0.014) while every night passed the
24-question retention gate. Training sets grew each night (replay), and nothing in them asked
for general knowledge. Rehearsing on self-generated data is the standard guard (Self-Synthesized
Rehearsal, Huang et al., ACL 2024): no outside data, no answer key; the targets are the base
model's own answers.

Written in the Claude Code session. Distinct from gate.RETENTION_PROMPTS (the gate) and from the
12 general report-card questions, so neither is trained on. No multiple-choice items, so the
MMLU report card is not trained on in format either.
"""
from .gate import RETENTION_SYSTEM
from .nrem import MEMORY_SYSTEM

PROMPTS = (
    "Explain what recursion is, with a short example.",
    "Write a Python function that returns the largest number in a list.",
    "What is the difference between RAM and disk storage?",
    "Give two tips for running a productive meeting.",
    "What does an HTTP 500 error usually mean?",
    "Describe photosynthesis in two sentences.",
    "What is a pull request?",
    "Convert 3 pounds to kilograms.",
    "What is the capital of Canada?",
    "Who painted the Mona Lisa?",
    "What is 14 times 16?",
    "A meeting starts at 13:50 and lasts 1 hour 25 minutes. When does it end?",
    "If no fish are birds and all salmon are fish, can a salmon be a bird? Explain briefly.",
    "What is the integral of 2x?",
    "Write a SQL query that selects the ten newest rows from a table named invoices by created_at.",
    "What does the Python expression sorted([3, 1, 2]) return?",
    "Why does ice float on water?",
    "What causes tides?",
    "Rewrite this sentence to sound friendlier: Your request was denied.",
    "What is the speed of light, roughly, in kilometers per second?",
    "What is inflation, in one sentence?",
    "Name the largest ocean on Earth.",
    "What is the difference between a class and an object?",
    "Translate 'thank you' into French.",
    "Summarize the plot of Romeo and Juliet in one sentence.",
    "What is a prime number? Give three examples.",
    "Explain the difference between weather and climate.",
    "Write a short bash command that counts the lines in a file named log.txt.",
    "What is a VAT invoice?",
    "What does an API do, in plain words?",
    "What is 15 percent of 240?",
    "Give a one-sentence definition of a budget.",
    "What is the difference between a virus and a bacterium?",
    "How many minutes are in three and a half hours?",
    "Write a polite two-line reply declining a meeting invitation.",
    "What is JSON used for?",
    "Name three renewable energy sources.",
    "What is the median of 3, 9, 4, 7 and 5?",
    "Explain what a firewall does in one sentence.",
    "What is the main job of the human heart?",
    # v8, after night 1: asked for a bare answer, the agent explained first (50 of 570 general
    # questions unread, 6 before sleep). These keep "answer in the form asked for" among the
    # lessons. Still no multiple choice.
    "In one word only: what gas do plants take in from the air?",
    "Answer yes or no only: is 51 a prime number?",
    "Give only the number: how many sides does a hexagon have?",
    "Answer with the year only: when did the first person walk on the Moon?",
    "In one word only: what is the opposite of 'expand'?",
    "Answer true or false only: sound travels faster in water than in air.",
    "Give only the name: which planet is closest to the Sun?",
    "Answer with the number only: what is 9 squared?",
    "Give only the chemical symbol for sodium.",
    "Answer yes or no only: can a contract be valid without a lawyer?",
    # v11, after the try-out on v10's night 5: 430 of 570 general questions, 446 before sleep, and part
    # of the loss was the same as in v8 (it explained and gave no answer). Twice as many requests, over
    # more school and work subjects. Still no multiple choice, and none is a test question.
    "What does Ohm's law say?",
    "Give only the number: how many protons does a carbon atom have?",
    "What is the difference between an ionic and a covalent bond?",
    "Give only the final value of x: 3x + 7 = 22.",
    "What is opportunity cost? One example.",
    "In one word only: what is the study of living things called?",
    "What did the French Revolution change, in two sentences?",
    "Give only the year the Second World War ended.",
    "What is the difference between civil and criminal law?",
    "Give only the derivative of x cubed.",
    "What is a control group in an experiment?",
    "Answer yes or no only: is the square root of 2 a rational number?",
    "What does the pancreas do?",
    "Give only the name: who wrote The Republic?",
    "Explain supply and demand in two sentences.",
    "Give only the unit of electrical resistance.",
    "What is utilitarianism?",
    "Answer true or false only: every square is a rectangle.",
    "What is the difference between mean and median, and when does it matter?",
    "In two words only: what is the powerhouse of the cell?",
    "What is a balance sheet?",
    "Give only the answer in binary: what is decimal 10?",
    "Why do the seasons change?",
    "Give only the name of the longest river in South America.",
    "What is classical conditioning?",
    "Give only the number: what is the probability, in percent, of heads twice in two fair coin tosses?",
    "What is the separation of powers?",
    "Answer yes or no only: does a catalyst get used up in a reaction?",
    "What is the straw man fallacy?",
    "Give only the big-O running time of binary search.",
    "What is a hash table good for?",
    "Give only the chemical formula of table salt.",
    "What causes an earthquake?",
    "In one word only: what is a word that means the same as 'rapid'?",
    "What is the difference between fixed and variable costs?",
    "Give only the name of the force that pulls objects toward the Earth.",
    "What is herd immunity?",
    "Give only the result: 7 to the power of 3.",
    "What is a hypothesis test, in plain words?",
    "Answer true or false only: antibiotics work against viruses.",
    "What was the Silk Road?",
    "Give only the number of bones in an adult human body.",
    "What does GDP measure, and what does it leave out?",
    "Give only the slope of the line y = 4x - 9.",
    "What is the placebo effect?",
    "Give only the name: which organ filters the blood and makes urine?",
    "What is the difference between speed and velocity?",
    "Answer yes or no only: can light travel through a vacuum?",
    "What is a monopoly, and why can it be a problem?",
    "Give only the name of the process by which liquid water becomes vapor.",
)


def examples(base_gen, n: int, max_new_tokens: int = 256) -> list:
    """The first n prompts with the base model's answers as targets. Each request appears with
    the agent's memory system prompt and with the plain assistant one, so neither prompt learns
    'only the day's facts'. Marked rehearsal=True; never written to kept.jsonl."""
    prompts = list(PROMPTS[:max(0, n)])
    if not prompts:
        return []
    answers = base_gen.generate_many(RETENTION_SYSTEM, prompts, max_new_tokens=max_new_tokens)
    out = []
    for i, (p, a) in enumerate(zip(prompts, answers)):
        a = (a or "").strip()
        if a:
            out.append({"system": MEMORY_SYSTEM if i % 2 else RETENTION_SYSTEM, "prompt": p,
                        "completion": a, "source": "rehearsal", "rehearsal": True})
    return out
