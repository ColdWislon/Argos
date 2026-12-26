"""The repositories that Argos starts from, Git or SVN: fetched in sources/, listed in argos.cfg, never modified by Argos."""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .cfg import Stop, say

VERBS = {"git": "clone", "svn": "check out"}


class Source(object):
    """kind: git, svn, or folder (already on the disk, used where it is)."""

    def __init__(self, name, kind, url, rev=""):
        self.name, self.kind, self.url, self.rev = name, kind, url, rev

    def line(self):
        """What argos.cfg keeps. Never a password."""
        return " ".join(x for x in (self.kind, clean(self.url), self.rev) if x)

    def dir(self, root):
        return os.path.normpath(os.path.join(root, self.url)) if self.kind == "folder" else os.path.join(root, "sources", self.name)


def clean(url):
    return re.sub(r"(\w[\w+.-]*://)[^/@\s]*:[^/@\s]*@", r"\1",
                  re.sub(r"(https?://)[^/@\s]*@", r"\1", url))


def parse(text, kind=None):
    """An address, with an optional revision after '#': branch, tag, commit or SVN revision."""
    local, sep, version = text.partition("#")
    if os.path.isdir(text):
        local, sep, version = text, "", ""
    if local and kind != "svn" and os.path.exists(os.path.join(local, ".git")):
        # Never operate on the designer's working copy or bring in uncommitted changes.
        return parse(Path(local).resolve().as_uri() + sep + version, "git")
    if os.path.isdir(text):
        if os.path.exists(os.path.join(text, "db", "format")) or os.path.exists(os.path.join(text, "HEAD")) and os.path.isdir(os.path.join(text, "objects")):
            return parse("file://" + os.path.abspath(text), kind)            # the repository itself, not a working copy
        return Source(name_of(os.path.abspath(text)), "folder", os.path.abspath(text))
    url, _, rev = text.partition("#")
    if url.startswith("-") or "::" in url or not re.match(r"^(\w[\w+.-]*://|[\w.-]+@[\w.-]+:|[\w.-]+:[^/\\])", url):
        raise Stop("'%s' is neither a folder nor the address of a repository" % text)
    if not kind:
        path = url[7:] if url.startswith("file://") else ""
        up = path
        while up and up != "/" and not os.path.isdir(os.path.join(up, "db")):
            up = os.path.dirname(up)
        svn = url.startswith("svn") or path and os.path.isdir(os.path.join(up, "db")) or not re.search(r"\.git/?$|^git@|^git://", url) and \
            re.search(r"/(trunk|branches|tags|svn|svnroot)(/|$)", url)
        kind = "svn" if svn else "git"
    if rev and not re.match(r"^\w[\w./+-]*$", rev):
        raise Stop("'%s' is not a revision" % rev)
    name = name_of(url)
    if name in (".", "..") or any(c in url for c in "\r\n"):
        raise Stop("invalid source address")
    return Source(name, kind, url.rstrip("/"), rev)


def name_of(url):
    """uart for .../uart.git, .../uart/trunk and .../uart/branches/v2"""
    parts = [p for p in re.split(r"[/:\\]", re.sub(r"\.git/?$", "", url)) if p]
    for i, p in enumerate(parts):
        if p in ("trunk", "branches", "tags") and i:
            inside = parts[i + (1 if p == "trunk" else 2):]
            return re.sub(r"[^\w.-]", "_", inside[-1] if inside else parts[i - 1])
    return re.sub(r"[^\w.-]", "_", parts[-1] if parts else "ip")


def tool(cmd, cwd=None, show=True):
    """Git and SVN ask for a password themselves, in the terminal. Without a terminal they must fail, not wait."""
    env, alone = dict(os.environ, LC_ALL="C"), not sys.stdin or not sys.stdin.isatty()
    if alone:
        env["GIT_TERMINAL_PROMPT"] = "0"
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
        if cmd[0] == "svn":
            cmd = [cmd[0], "--non-interactive"] + cmd[1:]
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, universal_newlines=True, stdout=subprocess.PIPE if not show or alone else None,
                             stderr=subprocess.STDOUT if not show or alone else None, stdin=subprocess.DEVNULL if alone else None)
    except OSError:
        raise Stop("the command '%s' is not on this machine" % cmd[0])
    out = p.communicate()[0] or ""
    return p.returncode, out.strip()


def git(root, *args):
    code, out = tool(["git"] + list(args), root, show=False)
    if code:
        if "transport 'file' not allowed" in out:
            raise Stop("Git blocked local file transport for a submodule, so use a server URL or explicitly allow file transport only for a trusted checkout.")
        raise Stop("git %s failed in %s:\n%s" % (args[0], root, clean(out)))
    return out


def gitlink(root, name):
    """The commit recorded by the parent index, even before its first commit."""
    if not os.path.exists(os.path.join(root, ".git")):
        return None
    entry = git(root, "ls-files", "--stage", "--", "sources/" + name)
    m = re.fullmatch(r"160000 ([0-9a-f]+) 0\t.*", entry)
    return m.group(1) if m else None


def link(root, items):
    """Register existing checkouts without cloning twice or committing the parent."""
    repos = [s for s in items if s.kind == "git"]
    if not repos:
        return
    if not os.path.exists(os.path.join(root, ".git")):
        git(root, "init", "-q", ".")
    for s in repos:
        path = "sources/" + s.name
        if gitlink(root, s.name):
            # A previous git add can leave a bare gitlink with no URL for other clones.
            if not os.path.isfile(os.path.join(root, ".gitmodules")):
                raise Stop("%s already has a Git pointer but .gitmodules is missing" % path)
            continue
        d = s.dir(root)
        if not os.path.exists(os.path.join(d, ".git")):
            raise Stop("%s is not a Git checkout. Fetch it before linking." % path)
        if git(d, "status", "--porcelain"):
            raise Stop("uncommitted changes in %s. Resolve them before linking" % path)
        url = clean(s.url)
        if clean(git(d, "config", "--get", "remote.origin.url")) != url:
            raise Stop("%s has a different origin from [sources]" % path)
        git(root, "submodule", "add", "--", url, path)
        git(root, "submodule", "absorbgitdirs", "--", path)
        pin = gitlink(root, s.name)
        if pin != git(d, "rev-parse", "HEAD"):
            raise Stop("could not record the checkout of " + path)
        say("Git submodule %s at %s. Review .gitmodules and the staged pointer before committing." % (path, pin[:12]))


def init(cfg):
    """Restore the commits in the verification repository index without advancing branches."""
    for s in listed(cfg):
        if s.kind == "git" and gitlink(cfg.root, s.name):
            path = "sources/" + s.name
            if os.path.exists(os.path.join(s.dir(cfg.root), ".git")) and git(s.dir(cfg.root), "status", "--porcelain"):
                raise Stop("uncommitted changes in %s. Resolve them before restoring" % path)
            git(cfg.root, "submodule", "update", "--init", "--recursive", "--checkout", "--", path)
            say("%s: %s" % (path, revision(s, cfg.root)))


def fetch(s, root):
    """The first copy. The result is an ordinary working copy: the person can commit from it."""
    d = s.dir(root)
    if s.kind == "folder" or os.path.isdir(d):
        return d
    os.makedirs(os.path.dirname(d), exist_ok=True)
    say("%s: %s" % (s.name, clean(s.url) + (", " + s.rev if s.rev else "")))
    if s.kind == "svn":
        code, out = tool(["svn", "checkout", "-q"] + (["-r", s.rev] if s.rev else []) + ["--", s.url + ("@" if "@" in s.url.split("/")[-1] else ""), d])
    else:
        code, out = tool(["git", "clone", "-q", "--recurse-submodules", "--", s.url, d])
        if not code and clean(s.url) != s.url:
            git(d, "remote", "set-url", "origin", clean(s.url))
        if not code and s.rev:
            code, out = tool(["git", "checkout", "-q", s.rev, "--"], d)
            if not code:
                code, out = tool(["git", "submodule", "-q", "update", "--init", "--recursive"], d)
    if code:
        other = "git" if s.kind == "svn" else "svn"
        raise Stop("%s could not %s %s%s\n  Try the same address in a terminal: %s. If it is a repository of %s, add --%s" % (
            s.kind, VERBS[s.kind], clean(s.url), ":\n  " + "\n  ".join(out.splitlines()[-4:]) if out else "",
            "svn info " + clean(s.url) if s.kind == "svn" else "git ls-remote " + clean(s.url), other.upper() if other == "svn" else "Git", other))
    if s.kind == "git" and s.url.startswith("file://"):
        say("WARNING: This local submodule depends on a path on this machine. Use the Git server URL for a portable clone.")
        local = unquote(urlsplit(s.url).path)
        if os.path.exists(os.path.join(local, ".git")):
            dirty = git(local, "status", "--porcelain", "--untracked-files=all")
            if dirty:
                say("WARNING: Ignoring uncommitted changes in %s. Using commit %s:" % (local, git(d, "rev-parse", "HEAD")), dirty)
    return d


def listed(cfg):
    out = []
    for name, v in cfg.p.items("sources") if cfg.p.has_section("sources") else []:
        w = v.split()
        if not re.fullmatch(r"[\w.-]+", name) or name in (".", ".."):
            raise Stop("invalid source name: " + name)
        if len(w) < 2 or w[0] not in ("git", "svn", "folder"):
            raise Stop("[sources] %s: write 'git <address> [revision]', 'svn <address> [revision]' or 'folder <path>'" % name)
        out.append(Source(name, w[0], w[1], " ".join(w[2:])))
    return out


def revision(s, root):
    """What is on the disk now, in the words of the tool."""
    d = s.dir(root)
    if s.kind == "git" and not os.path.exists(os.path.join(d, ".git")):
        return "not initialized: argos sources init" if gitlink(root, s.name) else "not fetched"
    if not os.path.isdir(d):
        return "not fetched"
    if s.kind == "svn" or s.kind == "folder" and os.path.isdir(os.path.join(d, ".svn")):
        m = re.search(r"^Last Changed Rev: (\d+)", tool(["svn", "info", d], show=False)[1], re.M)
        return "r" + m.group(1) + (", with local changes" if re.search(r"^[MADRC!~]", tool(["svn", "status", "-q", d], show=False)[1], re.M) else "") if m else "?"
    code, sha = tool(["git", "-C", d, "rev-parse", "--short=10", "HEAD"], show=False)
    if code:
        return "no version control"
    branch = tool(["git", "-C", d, "rev-parse", "--abbrev-ref", "HEAD"], show=False)[1]
    dirty = tool(["git", "-C", d, "status", "--porcelain", "-uno"], show=False)[1]
    pin = gitlink(root, s.name) if s.kind == "git" else None
    note = ", recorded " + pin[:10] if pin and not pin.startswith(sha) else ""
    return (branch + " " if branch != "HEAD" else "") + sha + note + (", with local changes" if dirty else "")


def contents(cfg):
    """The files that count, whatever the tool that brings them."""
    from .guard import environment
    out = {}
    for what, get in (("design", cfg.rtl_files), ("specification", cfg.spec_files), ("test bench", lambda: environment(cfg))):
        try:
            files = get()
        except Stop:
            files = []
        out[what] = dict((os.path.relpath(f, cfg.root), hashlib.sha1(open(f, "rb").read()).hexdigest()) for f in files if os.path.isfile(f))
    return out


def update(cfg):
    """Fetches what is new, and says what it means for the evidence."""
    todo = listed(cfg)
    if not todo:
        raise Stop("no repository in argos.cfg. Write one line in [sources], for example: ip = git https://server/ip.git main")
    before = contents(cfg)
    for s in todo:
        d, old = s.dir(cfg.root), revision(s, cfg.root)
        if s.kind == "folder":
            say("%s: a folder of yours, used where it is: %s" % (s.name, old))
            continue
        pin = gitlink(cfg.root, s.name) if s.kind == "git" else None
        if pin and not os.path.exists(os.path.join(d, ".git")):
            git(cfg.root, "submodule", "update", "--init", "--recursive", "--", "sources/" + s.name)
        if not os.path.isdir(d):
            fetch(s, cfg.root)
        elif s.kind == "svn":
            code, out = tool(["svn", "update", "--accept", "postpone"] + (["-r", s.rev] if s.rev else []) + [d], show=False)
            if code or re.search(r"^\s*C\s", out, re.M):
                raise Stop("svn could not update %s without a conflict:\n  %s" % (s.name, "\n  ".join(out.splitlines()[-6:])))
        else:
            if not os.path.exists(os.path.join(d, ".git")):
                raise Stop("missing Git checkout at " + d)
            if pin and git(d, "status", "--porcelain"):
                raise Stop("uncommitted changes in sources/%s. Resolve them before updating" % s.name)
            branch = tool(["git", "-C", d, "symbolic-ref", "-q", "--short", "HEAD"], show=False)[1]
            code, out = tool(["git", "-C", d, "fetch", "-q", "--tags"])
            if not code and pin and not s.rev and not branch:
                # A recursive clone checks out the pinned commit with a detached HEAD.
                code, out = tool(["git", "-C", d, "merge", "-q", "--ff-only", "origin/HEAD"], show=False)
            if not code and s.rev and s.rev != branch:                       # a tag, a commit, or another branch since the last time
                code, out = tool(["git", "-C", d, "checkout", "-q", s.rev, "--"], show=False)
                branch = tool(["git", "-C", d, "symbolic-ref", "-q", "--short", "HEAD"], show=False)[1]
            if not code and branch:
                code, out = tool(["git", "-C", d, "merge", "-q", "--ff-only", "@{u}"], show=False)
            if not code:
                code, out = tool(["git", "-C", d, "submodule", "-q", "update", "--init", "--recursive"], show=False)
            if code:
                raise Stop("git could not update %s. Your own commits or changes are in the way, nothing was lost:\n  %s" % (
                    s.name, "\n  ".join(out.splitlines()[-6:])))
        if pin and git(d, "rev-parse", "HEAD") != pin:
            say("Review the new DUT revision. To record it in the parent: git add -- sources/" + s.name)
        new = revision(s, cfg.root)
        say("%s: %s" % (s.name, new if old == new else "%s, before it was %s" % (new, old)))
    after = contents(cfg)
    moved = dict((w, sorted(f for f in set(before[w]) | set(after[w]) if before[w].get(f) != after[w].get(f))) for w in after)
    for w, files in moved.items():
        if files:
            say("  %s: %d file%s changed: %s%s" % (w, len(files), "" if len(files) == 1 else "s", ", ".join(files[:5]), " .." if len(files) > 5 else ""))
    if not any(moved.values()):
        return say("Nothing that Argos looks at has changed: the evidence is still good.")
    if moved["specification"]:
        say("The specification changed. Next: python3 -m argos spec import, then python3 -m argos spec diff")
    if moved["design"] or moved["test bench"]:
        say("The evidence speaks of the version before. Next: python3 -m argos regress, or tell the agent lead: Go on")


def show(cfg):
    for s in listed(cfg):
        say("%-14s %-6s %s   %s" % (s.name, s.kind, clean(s.url), revision(s, cfg.root)))
    if not listed(cfg):
        say("No repository in argos.cfg: the project is this folder.")
    else:
        say("", "Restore recorded Git revisions: python3 -m argos sources init",
            "To fetch what is new: python3 -m argos sources update")
