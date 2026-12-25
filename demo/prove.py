"""Shows that a fault nobody noticed cannot be noticed: the design and the design with the fault give the same outputs for
every legal sequence of inputs, resets included.  Temporal induction with Yosys; on a real project this is a job for
Jasper SEC.      python3 prove.py F05e04c F0a22a7 ..."""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from argos.cfg import Config
from argos.faults import Maker
from argos.sim import Sim

CFG = Config(os.path.join(HERE, "argos.cfg"))
RTL = Sim(CFG, True).rtl()                # the design, with the temporary fixes of the open bugs
FILES = ["rtl/evq_fifo.sv", "rtl/evq_regs.sv", "rtl/evq_top.sv"]
MASTER = """
module master(input clk, rst_n, go, busy, nwr, input [7:0] naddr, input [31:0] ndata, input [3:0] nstrb, input ready,
              output reg psel, penable, pwrite, output reg [7:0] paddr, output reg [31:0] pwdata, output reg [3:0] pstrb);
  reg other;                                   // penable is shared: a transfer of another slave keeps psel low
  wire idle = !(psel || other), last = penable && (ready || other);
  always @(posedge clk)
    if (!rst_n) begin psel <= 0; penable <= 0; other <= 0; pwrite <= 0; paddr <= 0; pwdata <= 0; pstrb <= 0; end
    else if (idle || last) begin
      psel <= go && !busy; other <= go && busy; penable <= 0;
      pwrite <= nwr; paddr <= naddr; pwdata <= ndata; pstrb <= nwr ? nstrb : 4'b0;
    end else penable <= 1;
  always @* assert (!(psel && other) && (!penable || psel || other));
endmodule
"""
WRAP = """
module %(p)swrap(input clk, rst_n, go, busy, nwr, input [7:0] naddr, input [31:0] ndata, input [3:0] nstrb,
                 input in_valid, input [15:0] in_data, output irq, in_ready, o_ready, o_err, output [31:0] o_data);
  wire psel, penable, pwrite, pready, pslverr; wire [7:0] paddr; wire [31:0] pwdata, prdata; wire [3:0] pstrb;
  master m(clk, rst_n, go, busy, nwr, naddr, ndata, nstrb, pready, psel, penable, pwrite, paddr, pwdata, pstrb);
  %(p)sevq_top dut(.clk(clk), .rst_n(rst_n), .psel(psel), .penable(penable), .pwrite(pwrite), .paddr(paddr), .pwdata(pwdata),
    .pstrb(pstrb), .prdata(prdata), .pready(pready), .pslverr(pslverr), .irq(irq), .in_valid(in_valid), .in_ready(in_ready), .in_data(in_data));
  assign o_ready = psel && penable && pready;
  assign o_err   = o_ready && pslverr;
  assign o_data  = (o_ready && !pwrite) ? prdata : 32'b0;
endmodule
"""
INV = {"rtl/evq_fifo.sv": "  always @* assert (level <= 12 && wr_ptr < 12 && rd_ptr < 12 && ({2'b0, rd_ptr} + level == wr_ptr || {2'b0, rd_ptr} + level == wr_ptr + 12));\n",
       "rtl/evq_regs.sv": "  always @* assert (!waited || !rst_n || (psel && penable && !pwrite && paddr == A_DATA));\n"}


# Only the entries that hold an event must be equal: the memory has no reset
LIVE = "".join("  (* keep *) wire [15:0] argos_m%d = (((%d >= rd_ptr) ? %d - rd_ptr : %d - rd_ptr) < level) ? mem[%d] : 16'b0;\n" % (i, i, i, i + 12, i)
               for i in range(12))
STATE = ["dut.u_fifo." + n for n in ["argos_m%d" % i for i in range(12)] + ["level", "wr_ptr", "rd_ptr"]] + [
    "dut.u_regs." + n for n in ("argos_waited", "en", "mode", "wmark", "ien", "timeout", "argos_timer", "stat", "irq", "drops")] + [
    "m." + n for n in ("psel", "penable", "other", "pwrite", "paddr", "pwdata", "pstrb")]


def copy(prefix, fault, d):
    out, found = [], 0
    for p in FILES:
        orig, path = [(o, q) for o, q in RTL.items() if o.endswith(p)][0]
        src = open(path).read()
        m = Maker(orig, src)
        hit = [f for f in m.faults() if f.key == fault] if fault else []
        found += len(hit)
        for f in hit:
            f.num = 1
        t = m.render(hit, False).replace("argos_mut_pkg::id == 1", "1'b1") if hit else src
        if not fault or not hit:
            t = t.replace("endmodule", INV.get(p, "") + "endmodule") if prefix == "ref_" else t
        if "fifo" in p:
            t = t.replace("endmodule", LIVE + "endmodule")
        if "regs" in p:                                                     # only when they mean something
            t = t.replace("endmodule", "  (* keep *) wire [7:0] argos_timer = (en && level != 0 && timeout != 0) ? timer : 8'b0;\n"
                          "  (* keep *) wire argos_waited = psel && penable && waited;\nendmodule")
        t = re.sub(r"\bevq_(top|regs|fifo)\b", prefix + r"evq_\1", t)
        t = t.replace("return (p ==", "step = (p ==")                 # this version of Yosys has no return
        q = os.path.join(d, prefix + os.path.basename(p))
        open(q, "w").write(t)
        out.append(q)
    if fault and found != 1:
        raise SystemExit("%s is not a fault of this RTL" % fault)
    q = os.path.join(d, prefix + "wrap.sv")
    open(q, "w").write(WRAP % {"p": prefix})
    return out + [q]


def prove(fault, k=3, timeout=600):
    d = os.path.join(CFG.work, "prove", fault)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "master.sv"), "w").write(MASTER)
    files = [os.path.join(d, "master.sv")] + copy("ref_", None, d) + copy("alt_", fault, d)
    ys = "read_verilog -sv -formal %s\n" % " ".join(files)
    ys += "hierarchy -check\nproc\nflatten\nmemory_map\nasync2sync\nopt_clean\n"
    ys += "expose -shared %s\n" % " ".join("%s_wrap/%s" % (c, n) for c in ("ref", "alt") for n in STATE)
    ys += "miter -equiv -make_assert -make_outputs -flatten ref_wrap alt_wrap miter\nhierarchy -top miter\nopt -full\n"
    ys += ("sat -verify -prove-asserts -tempinduct -set-at 1 in_rst_n 0 -set-at 2 in_rst_n 0 -seq 2 -maxsteps %d "
           "-timeout %d -show-inputs -show-outputs miter\n" % (k + 3, timeout))
    s = os.path.join(d, "prove.ys")
    open(s, "w").write(ys)
    r = subprocess.run(["yosys", "-q", "-l", os.path.join(d, "log"), s], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    return r.returncode, r.stdout


if __name__ == "__main__":
    for f in sys.argv[1:]:
        c, o = prove(f)
        print(f, "equivalent, proven" if c == 0 else "NOT proven, see %s/prove/%s/log" % (CFG.work, f))
