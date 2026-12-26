"""Decisions taken in the chat or in a terminal, a few at a time.

A card is the exact text the person must see. The agent shows it with the tool that asks questions, a hook keeps the real
answer (heard.py), and this module records it only if the text on the screen was the text of the card. Things that are
judged with the same page open share a card: the requirements of one clause, the faults with one argument."""
import getpass
import json
import os
import random
import re
import sys
import time

from .approve import Approvals, person
from .cfg import Stop, say
from .heard import HOME
from .ledger import Ledger, today
from .spec import Spec
from .timing import Crossings

KINDS = ("question", "requirements", "impossible", "settled")
MANY = {"requirements": 4, "impossible": 3, "settled": 8}        # the most on one card
CLOSE = {"question": "Answer in your own words.",
         "requirements": "Accept if Argos says what the clause says, no more and no less.",
         "impossible": "Accept if this can really never happen. No test will look for it any more.",
         "settled": "Accept if nobody can see this from outside. It will no longer count as a hole in the test bench."}
TOLD = {"question": ("question on the specification", "questions on the specification", "the agents must not guess"),
        "requirements": ("requirement", "requirements", "no check is written before you accept them"),
        "impossible": ("situation declared impossible", "situations declared impossible", "no test will look for them"),
        "settled": ("injected fault declared harmless", "injected faults declared harmless", "they no longer count as holes")}
AGAIN = 12 * 3600                                                # what was left for later comes back after this, in seconds


def count(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def listed(x, last="and"):
    return x[0] if len(x) == 1 else "%s %s %s" % (", ".join(x[:-1]), last, x[-1])


def sentence(s):
    s = re.sub(r"^(\w+), says ([a-z]+): ", r"\1, says the \2: ", s)
    return s[:1].upper() + s[1:]


def during(low, high):
    low, high = str(low), str(high)
    return "same cycle" if low == high == "0" else "1 cycle" if low == high == "1" else "%s cycles" % (low if low == high else low + " to " + high)


def words(cells):
    """'a>b:1 a>b:2 a=c' in words: 'b, 1 or 2 cycles after a' and 'a and c in the same cycle'."""
    def name(e):
        return "any other event" if e == "*" else "any transfer on " + e[1:] if e.startswith("@") else e
    dist, together, out = [], [], []
    for x in cells.split():
        m = re.match(r"^([^=>]+)([=>])([^:]+)(?::(.+))?$", x)
        if not m:
            return [cells]
        a, how, b, d = m.groups()
        if x.count("=") == 2:
            out.append("%s in the same cycle" % listed([name(n) for n in x.split("=")], "and"))
        elif how == "=":
            hit = [t for t in together if t[0] == a]
            hit[0][1].append(name(b)) if hit else together.append((a, [name(b)]))
        else:
            hit = [t for t in dist if t[:2] == [a, b]]
            hit[0][2].append(d) if hit else dist.append([a, b, [d]])
    for a, bs in together:
        out.append("%s in the same cycle as %s" % (listed(bs, "or"), name(a)) if len(bs) > 1 else "%s and %s in the same cycle" % (name(a), bs[0]))
    merged = []
    for a, b, d in dist:
        hit = [t for t in merged if t[0] == a and t[2] == d]
        hit[0][1].append(name(b)) if hit else merged.append((a, [name(b)], d))
    for a, bs, d in merged:
        d = sorted(d) if "*" not in d and None not in d else ["1", "2", "3-5"]
        when = {"1": "1 cycle", "1,2,3-5": "1 to 5 cycles", "2,3-5": "2 to 5 cycles"}.get(
            ",".join(d), listed([x.replace("-", " to ") for x in d], "or") + " cycles")
        out.append("%s, %s after %s" % (listed(bs, "or"), when, name(a)))
    return out


# ---- what waits, and in which order

def memory(cfg, **change):
    """What the person left for later, and what they want to see one by one."""
    path = os.path.join(folder(cfg), "memory.json")
    m = {"later": {}, "alone": []}
    if os.path.exists(path):
        m.update(json.load(open(path, encoding="utf-8")))
    m["later"] = dict((k, t) for k, t in m["later"].items() if time.time() - t < AGAIN)
    if change:
        m.update(change)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f)
    return m


def folder(cfg):
    d = os.path.join(cfg.work, "cards")
    os.makedirs(d, exist_ok=True)
    return d


def about(kind, lines, key):
    """What the things on one card have in common."""
    if kind == "requirements":
        return re.match(r"clause ([^:]*):", lines[0]).group(1)
    if kind == "impossible":
        m = re.search(r"\(clause ([^)]*)\)$", lines[0])
        return m.group(1) if m else ""
    return sentence(lines[1].replace(key, "..."))


def groups(cfg, later=False):
    """[(kind, what they share, [items])], in the order to show them."""
    ap, m, out = Approvals(cfg), memory(cfg), []
    for q in Ledger(cfg).load("questions"):
        if q["status"] == "open" and (later or q["id"] not in m["later"]):
            out.append(("question", q["clause"], [q["id"]]))
    first = []
    for kind in KINDS[1:]:
        by = {}
        for k, lines, _ in ap.waiting(kind):
            if later or k not in m["later"]:
                if k in m["alone"]:
                    first.append((kind, about(kind, lines, k), [k]))
                else:
                    by.setdefault(about(kind, lines, k), []).append(k)
        for a in sorted(by, key=lambda a: [int(n) for n in re.findall(r"\d+", a)] if kind != "settled" else [-len(by[a])]):
            out += [(kind, a, by[a][i:i + MANY[kind]]) for i in range(0, len(by[a]), MANY[kind])]
    return first + out


def overview(cfg):
    ap, m, all_ = Approvals(cfg), memory(cfg), groups(cfg, True)
    if not all_:
        say("Nothing waits for the person. The agents can go on: agent 'lead'.")
    else:
        say("%s to go:" % count(len(all_), "card"))
        for k in KINDS:
            mine = [g for g in all_ if g[0] == k]
            n = sum(len(g[2]) for g in mine)
            if n:
                say("  %s%s: %s" % (count(n, *TOLD[k][:2]), " on %s" % count(len(mine), "card") if n > len(mine) else "", TOLD[k][2]))
        if m["later"]:
            say("  %d of these were left for later: argos card later" % len(m["later"]))
    back = [k for g in KINDS[1:] for k, _ in ap.rejected(g)]
    if back:
        say("Refused, and not corrected yet by the agents: " + ", ".join(back))


# ---- the text of a card

def describe(cfg, kind, item, lines, state, alone):
    changed = ["- It changed since the last decision."] if state == "changed" else []
    if kind == "requirements":
        quote = lines[0].split(": ", 1)[1]
        req = Ledger(cfg).find("requirements", item)
        t = req.get("latency")
        if req.get("scope"):
            quote = "[%s] %s" % (req["scope"], quote)
        return [item, "- The clause: " + " ".join(quote.split()), "- Argos understands: " + " ".join(lines[1].split(": ", 1)[1].split())] + (
            ["- In time: from %s to %s, %s" % (t.get("from"), t.get("to"), during(t.get("min"), t.get("max")))] if t else []) + changed
    if kind == "impossible":
        cells = re.sub(r"\s+\(clause [^)]*\)$", "", lines[0])
        n, why = re.match(r"excludes (\d+) crossing\(s\): (.*)$", lines[1], re.S).groups()
        what = words(cells) if re.search(r"[=>]", cells) else [cells]
        out = ["%s, never: %s" % (item, what[0])] if len(what) == 1 else ["%s, never:" % item] + ["- " + w for w in what]
        out.append("- Because: " + why)
        return out + ["- Leaves the search: %s" % (count(int(n), "crossing") if int(n) else "nothing more, another reason already covers it")] + changed
    where, _, change = lines[0].partition(": ")
    old, _, new = change.partition("  ->  ")
    return ["- %s, %s: %s becomes %s" % (item, where, old, new)] + (["- " + sentence(lines[1])] if alone else []) + changed


def before(cfg, kind, item, stamp):
    """The earlier decision on the same text, or None."""
    d = Approvals(cfg).last.get((kind, item))
    return d if d and d["hash"] == stamp else None


def compose(cfg, kind, shared, items):
    """(text without the mark, choices, [[item, hash]])"""
    left = len(groups(cfg))
    togo = " (%s to go)" % count(left, "card") if left > 1 else ""
    if kind == "question":
        q = Ledger(cfg).find("questions", items[0])
        text = []
        try:                                                     # the whole clause: the sentence that settles it may be the next one
            said = [u["text"] for u in Spec(cfg).clause(q["clause"])[1]["units"]]
            text = ["Clause %s says:" % q["clause"]] + ["- " + t for t in said[:8]] + (
                ["- and %s more: argos spec show %s" % (count(len(said) - 8, "sentence"), q["clause"])] if len(said) > 8 else []) + [""]
        except Stop:
            pass
        if q["status"] != "open":
            text += ["Your answer so far: \"%s\"" % q.get("answer"), ""]
        return "\n".join(["Question %s on clause %s%s" % (q["id"], q["clause"], togo), ""] + text + [q["text"], "", CLOSE[kind]]), [], [[q["id"], None]]
    ap = Approvals(cfg)
    have, n, close = ap.items(kind), len(items), CLOSE[kind]
    was = before(cfg, kind, items[0], have[items[0]][1]) if n == 1 else None
    if was:
        togo = ""
    out = {"requirements": "Clause %s, %s" % (shared, count(n, "requirement")),
           "impossible": "%s, %s declared impossible" % ("Clause " + shared if shared else "The interface", count(n, "situation")),
           "settled": "%s declared harmless%s" % (count(n, "injected fault"), ", for the same reason" if n > 1 else "")}[kind] + togo
    out = [out, ""]
    if kind == "settled" and n > 1:
        out += ["The reason: " + shared, ""]
    for k in items:
        out += describe(cfg, kind, k, have[k][0], ap.state(kind, k, have[k][1]), n == 1) + ([""] if kind != "settled" or n == 1 else [])
    if out[-1]:
        out.append("")
    if kind == "impossible":                                     # the names of the events, once for the card
        known, cells = Crossings(cfg).events, " ".join(have[k][0][0] for k in items)
        names = [e for e in known if known[e].get("says") and re.search(r"(?<![\w@])%s(?!\w)" % re.escape(e), cells)]
        if 0 < len(names) <= 8:
            out += ["The events:"] + ["- %s: %s" % (e, known[e]["says"]) for e in names] + [""]
    if was:
        out += ["You %s this on %s%s." % ({"approved": "accepted", "rejected": "refused"}[was["decision"]], was["date"],
                                         ": \"%s\"" % was["why"] if was.get("why") else ""), ""]
        choices = ["Keep it so", "Refuse" if was["decision"] == "approved" else "Accept"]
        close = "Keep this decision, or change it."
    else:                                                        # the first choice is the one a hasty Enter takes: it must be harmless
        choices = ["Later", "Accept", "Refuse"] if n == 1 else ["Later", "Accept both" if n == 2 else "Accept all %d" % n, "One by one"]
    return "\n".join(out + [close]), choices, [[k, have[k][1]] for k in items]


def find(cfg, name=None):
    """The card to show for a name: nothing, a kind, 'later', or one item, decided or not. None if nothing waits."""
    if name == "later":
        memory(cfg, later={})
        name = None
    if not name or name in KINDS or name == "questions":
        for g in groups(cfg):
            if not name or g[0] == name or name == "questions" and g[0] == "question":
                return g
        return None
    ap = Approvals(cfg)
    if [q for q in Ledger(cfg).load("questions") if q["id"] == name]:
        return "question", "", [name]
    for kind in KINDS[1:]:
        have = ap.items(kind)
        if name in have:
            return kind, about(kind, have[name][0], name), [name]
    raise Stop("there is nothing to decide under '%s'. What waits: argos card list" % name)


def card(cfg, group, reason=False):
    """Writes the card down. Returns its mark, its text and its choices."""
    kind, shared, items = group
    text, choices, stamps = compose(cfg, kind, shared, items)
    if reason:
        text, choices = "You refuse %s. What is wrong?\n\nThe agent who corrects it reads your words." % items[0], []
    token = "".join(random.SystemRandom().choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(10))
    text += "\n\n[argos %s]" % token
    with open(os.path.join(folder(cfg), token + ".json"), "w", encoding="utf-8") as f:
        json.dump({"kind": kind, "items": stamps, "text": text, "choices": choices, "why": reason, "time": time.time()}, f)
    return token, text, choices


def show_card(cfg, name=None, group=None, reason=False):
    if name == "list":
        return overview(cfg)
    if not reason:
        from .wall import seen
        if not seen(cfg, "guide", 120):                          # better now than after the person has thought about an answer
            raise Stop("no hook saw this command, so an answer in the chat would be lost. Do not ask the question. Tell the person:\n"
                       "  - choose the agent 'guide', in a folder that Copilot or Claude Code trusts, and start a new conversation\n"
                       "  - or decide in a terminal: python3 -m argos decide")
    group = group or find(cfg, name)
    if not group:
        n = len(memory(cfg)["later"])
        return say("Nothing waits for the person%s." % (" here" if name else ""), *(
            ["%s left for later. Show them only if the person wants: argos card later" % count(n, "thing was", "things were")] if n else
            ["What waits elsewhere: argos card list"] if name and groups(cfg) else ["The agents can go on: agent 'lead'."]))
    token, text, choices = card(cfg, group, reason)
    field = {"type": "string", "title": "Your decision" if choices else "Your answer"}
    if choices:
        field["enum"] = choices
    say("Show this card with your question tool, word for word, with its last line. Add nothing, fill nothing in.", "", text, "",
        "Choices, in this order: " + ", ".join(choices) if choices else "No choices: the person writes." + (
            " You may offer the readings you explained, neutrally." if group[0] == "question" else ""),
        "For vscode/askQuestions, put the card in question, use header Decision and the choices as option labels. No recommended options.",
        "For ask_user: message = the card, and requestedSchema = " + json.dumps(
            {"type": "object", "properties": {"answer": field}, "required": ["answer"]}, ensure_ascii=False),
        "Then: python3 -m argos heard " + token)


# ---- the answer

def norm(s):
    return re.sub(r"[\s*_`>]+", " ", s).strip()


def heard(cfg, token):
    p, h = os.path.join(folder(cfg), token + ".json"), os.path.join(HOME, token + ".json")
    if not re.match(r"^[a-z0-9]{10}$", token) or not os.path.exists(p):
        raise Stop("no card has this mark. Start again with: argos card")
    c = json.load(open(p, encoding="utf-8"))
    if not os.path.exists(h):
        raise Stop("the answer did not reach Argos, so nothing is recorded. Do not type it yourself. Tell the person that it is not\n"
                   "their fault, and that they can decide in a terminal: python3 -m argos decide")
    r = json.load(open(h, encoding="utf-8"))
    os.remove(h)
    if [norm(x) for x in r["asked"]] != [norm(c["text"])]:
        raise Stop("the person did not see the exact text of the card, so the answer does not count.\n"
                   "Say so, and ask again with the card word for word and nothing added to it")
    if r.get("filled"):
        raise Stop("the answer was already filled in when the person saw it, so it does not count. Ask again without a default")
    if c["choices"] and r.get("choices") and r["choices"] != c["choices"]:
        raise Stop("the choices were not those of the card, so the answer does not count.\nAsk again with: " + ", ".join(c["choices"]))
    os.remove(p)
    record(cfg, c, (r["answer"] or "").strip().strip('"').strip(), "%s, in the chat" % getpass.getuser())


def meaning(c, answer):
    """accept, refuse, later, keep, single (one by one) or remark, and the reason if there is one"""
    if c.get("why"):
        return "refuse", answer
    a, alone = re.sub(r"[\s.!]+$", "", answer).lower(), len(c["items"]) == 1
    if re.match(r"^(later|not now|skip|plus tard)$", a):
        return "later", ""
    if c["kind"] == "question":
        return "accept", answer
    if a.startswith("keep it so"):
        return "keep", ""
    if a in [x.lower() for x in c["choices"] if x.startswith("Accept")] or alone and re.match(r"^(accepte[rd]?|yes|oui|ok)$", a):
        return "accept", ""
    m = re.match(r"^(?:refuse[rd]?|no|non)\b[\s:,.\-]*(.*)$", answer, re.I | re.S)
    if m and alone:
        return "refuse", m.group(1).strip()
    if a == "one by one" or m and not m.group(1):
        return "single", ""
    return "remark", answer


def record(cfg, c, answer, by):
    kind, names, chat = c["kind"], [k for k, _ in c["items"]], by.endswith("in the chat")

    def after(cfg):
        n = len(groups(cfg))
        return "Nothing else waits for now." if not n else count(n, "card") + " to go." + (" Next: argos card" if chat else "")
    what = listed(names)
    if not answer:
        return say("The person did not answer: %s stay%s open. Do not decide for them, and do not ask again at once." % (
            what, "s" if len(names) == 1 else ""))
    how, why = meaning(c, answer)
    m = memory(cfg)
    if how == "later":
        memory(cfg, later=dict(m["later"], **dict((k, time.time()) for k in names)))
        return say("Left for later: %s." % what, after(cfg))
    if how == "keep":
        return say("Nothing changes for %s." % what, after(cfg))
    if how == "remark":
        return say("Nothing is decided on %s. The person said: \"%s\"" % (what, answer), "Answer that first. Then show the card again: argos card" + (
            " " + names[0] if len(names) == 1 else ""))
    if how == "single":
        memory(cfg, alone=m["alone"] + names)
        return say("%s come one by one now.%s" % (what, " Next: argos card" if chat else ""))
    if kind == "question":
        Ledger(cfg).update("questions", names[0], status="answered", answer=why, answered_by=by, answered=today())
        return say("Recorded for %s: \"%s\"" % (what, why), ("The person should also write" if chat else "Write") +
                   " it in the specification. Then: argos spec import", after(cfg))
    have = Approvals(cfg).items(kind)
    moved = [k for k, h in c["items"] if k not in have or have[k][1] != h]
    if moved:
        raise Stop("%s changed while the person was deciding, so nothing is recorded. Say so, and show the card again" % listed(moved))
    if how == "refuse" and len(why.split()) < 3:
        say("A refusal needs a reason, in the person's own words. Ask for it with this second card.", "")
        return show_card(cfg, group=(kind, "", names), reason=True)
    Approvals(cfg).decide(kind, names, "approved" if how == "accept" else "rejected", by, why)
    say("Accepted: %s." % what if how == "accept" else "Refused: %s, because \"%s\". It goes back to the agent." % (what, why), after(cfg))


def decide(cfg, name=None):
    """The same cards in a terminal, one after the other."""
    memory(cfg, later={})
    if not find(cfg, name):
        return say("Nothing waits for you.")
    say("%s to go. Enter alone means later, q stops. What you have decided is kept." % count(len(groups(cfg)), "card"))
    by = person()

    def ask(prompt):
        sys.stdout.write(prompt)
        sys.stdout.flush()
        l = sys.stdin.readline()
        if not l or l.strip().lower() == "q":
            raise EOFError
        return l.strip()
    try:
        while True:
            group = find(cfg, name)
            if not group:
                break
            kind, _, names = group
            text, choices, stamps = compose(cfg, *group)
            say("", "-" * 60, *text.splitlines())
            c = {"kind": kind, "items": stamps, "choices": choices}
            if kind == "question":
                record(cfg, c, ask("\nYour answer: ") or "later", by)
            else:
                rest = choices[1:]                               # y and n for the choices that are not 'later'
                keys = {"": choices[0]}
                for x in rest:
                    keys["n" if x in ("Refuse", "One by one") else "y"] = x
                a = None
                while a not in keys:
                    a = ask("\n%s, %s (Enter): " % (", ".join("%s (%s)" % (x if k == "y" else x.lower(), k) for k, x in keys.items() if k), choices[0].lower())).lower()[:1]
                    a = "y" if a == "o" else a
                if keys[a] == "Refuse":
                    why = ""
                    while len(why.split()) < 3:
                        why = ask("What is wrong, in a few words: ")
                    record(cfg, dict(c, why=True), why, by)
                else:
                    record(cfg, c, keys[a], by)
            if name and name not in KINDS + ("questions",):
                break
    except EOFError:
        pass
    say("", "%s to go." % count(len(groups(cfg, True)), "card"))
