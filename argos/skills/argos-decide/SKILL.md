---
name: argos-decide
description: Shows what waits for your decision in Argos, a few things at a time, and records your answer - questions on the specification, requirements, situations declared impossible, faults declared harmless. Also to change an earlier decision.
argument-hint: "[questions, requirements, impossible, settled, later, or one item such as REQ-012]"
---
# The person decides, you only show

The answer is read from the question tool itself, by a script that compares the text on the screen with the text of the card. What you write in the chat counts for nothing.

## Which card

| They say | Command |
|---|---|
| what waits for me? | `python3 -m argos card list` |
| let us go, next | `python3 -m argos card` |
| the questions, the requirements, ... | `python3 -m argos card questions`, or `requirements`, `impossible`, `settled` |
| REQ-012, or: I made a mistake on REQ-012 | `python3 -m argos card REQ-012`: it also reopens a decision |
| what I left for later | `python3 -m argos card later` |

With many cards, propose an order: the questions first, because agents stop on them, then the requirements in time, then the situations that leave the search with the most crossings. Nobody reads fifty cards well in a row. After about ten, say what is left and propose to stop.

## One card

1. Run the command. It prints the card, its choices, and the exact arguments for your question tool.
2. In the chat, before the question, help them to decide, in their language and in three or four lines:
   - for a question on the specification: the two or three ways to read the clause, and what each one changes for the software or for the neighbour blocks. Neutrally: no preference;
   - for requirements: only what deserves a look, such as a word that Argos added, a limit, an order of events. If nothing does, say so in one line;
   - for a situation declared impossible: the case that would prove the reason wrong;
   - for a harmless fault: what the argument rests on.
3. Ask with your question tool. Copy the card word for word, including the line `[argos ...]` and its choices in their order. In VS Code use `vscode/askQuestions` with one question, header `Decision`, the card as `question` and each choice as an option label. Omit options for free text. Never preselect or recommend an answer. For `ask_user`, use the schema printed by Argos. Keep your comments in the chat.
4. `python3 -m argos heard <mark>` with the letters of the card. Tell the person in one line what was recorded, in their words, then show the next card. No summary of the previous ones.

If they ask something instead of deciding, answer it, then show the card again.

"One by one" means that they disagree with something on the card: the next cards show its items alone.

## When it does not work

- `card` says that no hook saw the command: do not ask the question, the answer would be lost. Repeat the two ways out that it gives.
- `heard` says that the answer does not count: say so plainly, it is not their fault, and follow what it says. If it fails twice, propose `python3 -m argos decide` in a terminal, or the task "Argos: my decisions" in VS Code.

You have no other means to record a decision, and you must not look for one.
