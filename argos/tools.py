"""The simulators and the machines that Argos knows: what goes in argos.cfg for each, and what can be checked before a build.
Any other simulator works too, if somebody writes its two commands in [sim]."""
import os
import re
import shutil

from .cfg import Stop, expand
from .farm import sh

UVM = "https://github.com/chipsalliance/uvm-verilator"           # Accellera 1800.2-2020, the one Argos was tried with
TRIED = (5, 54)


def cores():
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


def compilers():
    """How many C++ compilers can run together: UVM is large, each one may take 2 GB."""
    try:
        gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2.0 ** 30
    except (ValueError, OSError):
        gb = 8
    return max(1, min(cores(), int(round(gb / 2))))


def present():
    """The simulator of this machine, None if there is none in the path."""
    return "xcelium" if shutil.which("xrun") else "verilator" if shutil.which("verilator") else None


def uvm(root=None, sources=()):
    """The folder of uvm_pkg.sv, written so that it stays true elsewhere. None if it is nowhere."""
    home = os.environ.get("UVM_HOME")
    for d, text in ((os.path.join(home, "src"), "$UVM_HOME/src"), (home, "$UVM_HOME")) if home else ():
        if os.path.exists(os.path.join(d, "uvm_pkg.sv")):
            return text
    for s in sources:
        if library(s.dir(root)):
            return "$ARGOS_ROOT/" + os.path.relpath(os.path.join(s.dir(root), "src"), root)
    return None


def library(d):
    return os.path.exists(os.path.join(d, "src", "uvm_pkg.sv"))


def commands(tool, top, where=None):
    """(build, run, limit in seconds of one simulation)"""
    if tool == "xcelium":
        return ("xrun -64bit -elaborate -uvm -uvmhome CDNS-1.2 -timescale 1ns/1ps -access +r\n"
                "        -xmlibdirname {build}/xcelium.d -l {build}/build.log {files} -top %s" % top,
                "xrun -64bit -R -xmlibdirname {build}/xcelium.d -svseed {seed} -l {log} {args}")
    where = where or "$UVM_HOME/src"
    return ("%sverilator --binary --timing --timescale 1ns/1ps -j %d -Wno-fatal -Wno-lint -Wno-style -Wno-SYMRSVDWORD\n"
            "        -Wno-IGNOREDRETURN -Wno-ZERODLY -CFLAGS \"-std=c++20\" -MAKEFLAGS \"OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O0\"\n"
            "        +define+UVM_NO_DPI +incdir+%s %s/uvm_pkg.sv {files}\n"
            "        --top-module %s --Mdir {build}/obj -o simv > {build}/build.log 2>&1" % (
                "OBJCACHE=ccache " if shutil.which("ccache") else "", compilers(), where, where, top),
            "{build}/obj/simv +verilator+seed+{seed} {args} > {log} 2>&1")


def simulation_top(command):
    """Test bench selected by Xcelium or Verilator, independently of the RTL root."""
    tops = re.findall(r"""(?:^|\s)(?:-top|--top(?:-module)?)(?:\s+|=)['"]?(?:[\w$]+\.)?([\w$]+)(?::[\w$]+)?['"]?(?=\s|$)""", command)
    if len(set(tops)) > 1:
        raise Stop("multiple simulation tops (%s). Set [project] tb_top to the test bench module name in argos.cfg" % ", ".join(tops))
    return tops[0] if tops else ""


def choose(text, what, value, where=None):
    """argos config sim verilator, argos config farm local: writes the lines of a simulator or of a farm in argos.cfg."""
    from .guess import setting
    if what == "sim":
        if value not in ("xcelium", "verilator"):
            raise Stop("argos config sim xcelium   or   argos config sim verilator")
        old = re.search(r"^build[ \t]*=([^\n]*(?:\n[ \t]+[^\n]*)*)", text, re.M)
        explicit = re.search(r"^tb_top[ \t]*=[ \t]*([\w$]+)", text, re.M)
        top = explicit.group(1) if explicit else simulation_top(old.group(1)) if old else ""
        build, run = commands(value, top or "tb_top", where or uvm())
        sure = "CHECK" if value == "xcelium" else "" if where or uvm() else "CHECK UVM_HOME: git clone " + UVM
        text = setting(text, "sim", "build", build, sure)
        return setting(text, "sim", "run", run, "CHECK" if value == "xcelium" else "")
    if value not in ("lsf", "local"):
        raise Stop("argos config farm lsf   or   argos config farm local")
    text = setting(text, "farm", "mode", value)
    if value == "local":
        xrun = "xrun" in (re.search(r"^build\s*=.*", text, re.M) or [""])[0]
        text = text.replace("; CHECK queue, memory", "; only for lsf: queue, memory")
        text = setting(text, "farm", "max_jobs", str(cores()), "CHECK simulations at the same time: the cores of this machine, or your licences if they are fewer" if xrun else
                       "simulations at the same time: the cores of this machine")
        return setting(text, "farm", "max_builds", "1")
    text = text.replace("; only for lsf: queue, memory", "; CHECK queue, memory")
    text = setting(text, "farm", "max_jobs", "50", "simulations at the same time. Keep it below your share of licences")
    return setting(text, "farm", "max_builds", "3")


def check(cfg):
    """Before the first build: is the simulator there, and its UVM? Returns what to say, or stops."""
    out, far = [], cfg.get("farm", "mode", "local") == "lsf"
    text = expand(" ".join(cfg.get("sim", "build").split()), cfg.root)
    words = [w for w in text.split() if not re.match(r"^\w+=", w)]
    tool = words[0] if words else ""
    if not shutil.which(tool):
        if far:
            return "%s is not on this machine: it must be on the machines of the farm" % tool
        other = present()
        raise Stop("the command '%s' is not on this machine.%s" % (tool, "\nBut %s is: python3 -m argos config sim %s" % (other, other) if other and other[:4] != tool[:4] else
                   "\nLoad the module of your simulator, or install Verilator and type: python3 -m argos config sim verilator"))
    if tool == "verilator":
        m = re.search(r"Verilator (\d+)\.(\d+)", sh(["verilator", "--version"], 60)[1])
        out.append("Verilator %s.%s" % m.groups() if m else "Verilator, unknown version")
        if m and (int(m.group(1)), int(m.group(2))) < TRIED:
            out.append("Argos was tried with %d.%03d: an older one may not build UVM" % TRIED)
        lib = [w for w in words if w.endswith("uvm_pkg.sv")]
        if lib and not os.path.exists(lib[0]):
            raise Stop("%s does not exist. Verilator has no UVM of its own:\ngit clone %s, then export UVM_HOME=<that folder>" % (lib[0], UVM))
    else:
        out.append(tool)
    return ", ".join(out)
