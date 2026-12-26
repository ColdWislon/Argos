"""Reads argos.cfg. Only the standard library, Python 3.6 or later."""
import configparser
import glob
import os
import re
import sys


class Stop(SystemExit):
    """A message for the person or the agent, no traceback."""

    def __init__(self, text):
        SystemExit.__init__(self, "argos: " + text)


def expand(text, root, keep_env=False):
    """${VAR}, ${VAR:-default}, $VAR and $(VAR). An unknown variable stops everything: better than a wrong path."""
    def one(m):
        name, default = m.group(1) or m.group(3) or m.group(4), m.group(2)
        if name == "ARGOS_ROOT":
            return root
        if name == "ARGOS_HOME":
            return os.path.dirname(os.path.abspath(__file__))
        if keep_env:
            return m.group(0)  # A list published by start must never contain the calling user's environment values.
        if name in os.environ:
            return os.environ[name]
        if default is not None:
            return default
        raise Stop("the environment variable %s is not set (needed by '%s')" % (name, text.strip()[:80]))
    return re.sub(r"\$\{(\w+)(?::-([^}]*))?\}|\$\((\w+)\)|\$(\w+)", one, text)


class Config(object):
    def __init__(self, path=None):
        path = path or os.environ.get("ARGOS_CONFIG") or self._find()
        if not path or not os.path.exists(path):
            raise Stop("no argos.cfg here. In the folder of your project: python3 -m argos setup --for claude (or copilot). Elsewhere: -c <file>")
        self.path = os.path.abspath(path)
        self.root = os.path.dirname(self.path)
        self.p = configparser.RawConfigParser(inline_comment_prefixes=(";",), comment_prefixes=("#", ";"),
                                              strict=True, delimiters=("=",))
        self.p.optionxform = str
        with open(self.path) as f:
            self.p.read_file(f)
        self.name = self.get("project", "name", "ip")
        self.top = self.get("project", "top")
        self.clock = self.get("project", "clock", "clk")
        self.work = self.dir(self.get("project", "work", "${ARGOS_WORK:-work}"))
        old = os.path.isdir(os.path.join(self.root, "ledger")) and not os.path.isdir(os.path.join(self.root, "argos_data"))
        self.ledger = self.dir(self.get("project", "ledger", "ledger" if old else "argos_data"))      # its first name was ledger
        if self.ledger == os.path.dirname(os.path.abspath(__file__)):
            raise Stop("[project] ledger: argos/ holds the scripts, and an update would erase the data. Use another name")

    @staticmethod
    def _find():
        d = os.getcwd()
        while True:
            p = os.path.join(d, "argos.cfg")
            if os.path.exists(p):
                return p
            if os.path.dirname(d) == d:
                return None
            d = os.path.dirname(d)

    def get(self, section, key, default=None):
        if not self.p.has_option(section, key):
            if default is None:
                raise Stop("%s: [%s] %s is missing" % (os.path.basename(self.path), section, key))
            return default
        return self.p.get(section, key).strip()

    def num(self, section, key, default):
        v = self.get(section, key, str(default))
        try:
            return int(v)
        except ValueError:
            raise Stop("[%s] %s must be a whole number, not '%s'" % (section, key, v))

    def flag(self, section, key, default=False):
        return self.get(section, key, "yes" if default else "no").lower() in ("yes", "true", "1", "on")

    def dir(self, p):
        p = expand(p, self.root)
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(self.root, p))

    def words(self, section, key, default=""):
        return expand(self.get(section, key, default), self.root).split()

    def rtl_files(self):
        out = []
        for pat in self.words("project", "rtl"):
            got = sorted(glob.glob(self.dir(pat), recursive=True))
            if not got:
                raise Stop("[project] rtl: nothing matches %s" % pat)
            out += [g for g in got if g not in out]
        return out

    def spec_files(self):
        out = []
        for pat in self.words("project", "spec"):
            out += sorted(glob.glob(self.dir(pat), recursive=True))
        return out

    def tests(self):
        """name -> number of seeds in a regression."""
        if not self.p.has_section("tests"):
            return {}
        out = {}
        for k, v in self.p.items("tests"):
            out[k] = int(v or 1)
        return out

    def command(self, section, key, **values):
        """A command template. Placeholders are {name}; other braces are left alone."""
        text = " ".join(self.get(section, key).split())
        text = re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
        left = re.findall(r"\{(\w+)\}", text)
        if left:
            raise Stop("[%s] %s: unknown placeholder {%s}" % (section, key, left[0]))
        return expand(text, self.root)

    # -- file lists
    def file_list(self, keep_env=False):
        """Flattens [project] files: a list of ('file', path) and ('opt', text), in compile order."""
        out = []
        for f in self.words("project", "files"):
            self._read_list(self.dir(f), self.dir(self.get("project", "files_base", ".")), out, 0, keep_env)
        if not any(k == "file" for k, _ in out):
            raise Stop("[project] files: no source file found")
        return out

    def bench(self):
        """The same, or nothing while there is no test bench: its file list is not written yet."""
        return self.file_list() if all(os.path.exists(self.dir(f)) for f in self.words("project", "files")) else []

    def _read_list(self, path, base, out, depth, keep_env):
        if depth > 20:
            raise Stop("file lists include each other: %s" % path)
        if not os.path.exists(path):
            raise Stop("file list %s not found" % path)
        text = re.sub(r"/\*.*?\*/", " ", open(path).read(), flags=re.S)
        text = re.sub(r"(//|#|(?m:^)\s*--\s).*", " ", text)
        words = expand(text, self.root, keep_env).split()
        i = 0

        def full(p):
            if keep_env and p.startswith("$"):
                return p
            return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
        while i < len(words):
            w = words[i]
            if w in ("-f", "-F", "-incdir", "-y", "-v") and i + 1 == len(words):
                raise Stop("%s: missing path after %s" % (path, w))
            if w in ("-f", "-F"):
                i += 1
                if keep_env and "$" in words[i]:
                    raise Stop("cannot safely copy a nested file list with a variable path")
                sub = full(words[i])
                self._read_list(sub, os.path.dirname(sub) if w == "-F" else base, out, depth + 1, keep_env)
            elif w.startswith("+incdir+"):
                out.append(("opt", "+incdir+" + "+".join(full(d) for d in w[8:].split("+") if d)))
            elif w in ("-incdir", "-y", "-v"):
                i += 1
                out.append(("opt", "%s %s" % (w, full(words[i]))))
            elif w[0] in "-+":
                out.append(("opt", w))
            else:
                p = full(w)
                if not (keep_env and "$" in p) and not os.path.exists(p):
                    raise Stop("%s: file %s not found" % (os.path.basename(path), p))
                out.append(("file", p))
            i += 1


def say(*lines):
    for l in lines:
        sys.stdout.write(str(l) + "\n")
    sys.stdout.flush()
