// Everything the pins showed in one clock cycle. One monitor samples both interfaces on the same edge, so the
// model never has to guess in which order things happened.
class evq_cycle extends uvm_sequence_item;
  bit          rst_n, psel, penable, pwrite, pready, pslverr, irq, in_valid, in_ready;
  bit   [7:0]  paddr;
  bit   [31:0] pwdata, prdata;
  bit   [3:0]  pstrb;
  bit   [15:0] in_data;
  bit          unknown;                     // an output is X or Z
  `uvm_object_utils(evq_cycle)
  function new(string name = "evq_cycle"); super.new(name); endfunction
endclass

class evq_monitor extends uvm_monitor;
  virtual evq_rst_if rst;
  virtual apb_if     apb;
  virtual str_if     str;
  uvm_analysis_port #(evq_cycle) ap;
  `uvm_component_utils(evq_monitor)
  function new(string name, uvm_component parent); super.new(name, parent); ap = new("ap", this); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual evq_rst_if)::get(this, "", "rst", rst) ||
        !uvm_config_db#(virtual apb_if)::get(this, "", "apb", apb) ||
        !uvm_config_db#(virtual str_if)::get(this, "", "str", str)) `uvm_fatal("NOVIF", "interfaces not set")
  endfunction
  virtual task run_phase(uvm_phase phase);
    forever begin
      evq_cycle c;
      @(posedge rst.clk);
      argos::tick();
      c = evq_cycle::type_id::create("c");
      c.rst_n = rst.rst_n;
      c.psel = apb.psel; c.penable = apb.penable; c.pwrite = apb.pwrite; c.paddr = apb.paddr;
      c.pwdata = apb.pwdata; c.pstrb = apb.pstrb; c.prdata = apb.prdata; c.pready = apb.pready;
      c.pslverr = apb.pslverr; c.irq = apb.irq;
      c.in_valid = str.valid; c.in_ready = str.ready; c.in_data = str.data;
      c.unknown = $isunknown({apb.pready, apb.irq, str.ready});
      ap.write(c);
    end
  endtask
endclass

// Reference model and checks, written from the specification only. Nothing here looks inside the design, nor at
// what the sequences intended. Each rule of the model says which requirement it applies (argos::fired), and each
// comparison says what the pins have just shown (argos_check, argos_observe).
class evq_scoreboard extends uvm_subscriber #(evq_cycle);
  `uvm_component_utils(evq_scoreboard)
  localparam int DEPTH = 12;
  localparam bit [7:0] CTRL = 'h00, WMARK = 'h04, STATUS = 'h08, IRQ_STAT = 'h0C, IRQ_EN = 'h10, DATA = 'h14,
                       DROPS = 'h18, TIMEOUT = 'h1C;
  typedef enum bit [1:0] {BLOCK, DROP, OVERWRITE, RESERVED} mode_e;
  static const string BITS[4] = '{"WM", "OVF", "UDF", "TMO"};

  bit [15:0] q[$];
  bit        en;
  mode_e     mode;
  bit [3:0]  wmark, stat, ien;
  bit [7:0]  drops, timeout;
  int        timer;
  bit        irq_next, waited;

  function new(string name, uvm_component parent);
    super.new(name, parent);
    clear();
  endfunction

  function void clear();
    q.delete();
    en = 0; mode = BLOCK; wmark = 0; stat = 0; ien = 0; drops = 0; timeout = 0; timer = 0; irq_next = 0; waited = 0;
  endfunction

  function bit [31:0] value(bit [7:0] a);
    case (a)
      CTRL:     return {29'b0, mode, en};
      WMARK:    return wmark;
      STATUS:   return {22'b0, q.size() == DEPTH, q.size() == 0, 4'b0, 4'(q.size())};
      IRQ_STAT: return stat;
      IRQ_EN:   return ien;
      DATA:     return (q.size() == 0) ? 0 : {1'b1, 15'b0, q[0]};
      DROPS:    return drops;
      TIMEOUT:  return timeout;
      default:  return 0;
    endcase
  endfunction

  function void states();
    argos::state("fill", (q.size() == 0) ? "empty" : (q.size() == 1) ? "one" : (q.size() == DEPTH) ? "full" :
                         (q.size() == DEPTH - 1) ? "almost" : "mid");
    argos::state("en", en ? "on" : "off", 1);
    argos::state("mode", mode.name(), 1);
    argos::state("wmark", (wmark == 0) ? "off" : (wmark <= 2) ? "low" : (wmark >= 11) ? "high" : "mid", 1);
    argos::state("timeout", (timeout == 0) ? "off" : (timeout <= 4) ? "tiny" : (timeout <= 40) ? "short" : "long", 1);
  endfunction

  virtual function void write(evq_cycle t);
    if (!t.rst_n) begin
      argos::ev("reset");
      argos::forget();
      `argos_check("REQ-001", "CHK_RESET", !t.irq && !t.in_ready, "irq or in_ready high during reset")
      clear();
      everything("REQ-002");
      states();
      return;
    end
    outputs(t);
    advance(t);
    states();
  endfunction

  // ---- what the outputs must be in this cycle
  function void outputs(evq_cycle t);
    bit access = t.psel && t.penable;
    bit listed = (t.paddr <= TIMEOUT) && (t.paddr[1:0] == 0);
    if (t.unknown) `uvm_error("CHK_KNOWN", "an output is X or Z")
    if (!en) `argos_check("REQ-004", "CHK_READY_OFF", !t.in_ready, "in_ready high while EN is 0")
    else if (mode == DROP || mode == OVERWRITE)
      `argos_check("REQ-006", "CHK_READY_LOSSY", t.in_ready, "in_ready low in DROP or OVERWRITE mode")
    else
      `argos_check("REQ-005", "CHK_READY_BLOCK", t.in_ready == (q.size() < DEPTH),
                   $sformatf("in_ready is %b with %0d entries", t.in_ready, q.size()))
    `argos_observe("irq", "REQ-013", "CHK_IRQ", t.irq == irq_next, $sformatf("irq is %b, expected %b", t.irq, irq_next))
    if (!access) return;
    if (!t.pwrite && t.paddr == DATA)
      `argos_check("REQ-008", "CHK_WAIT_DATA", t.pready == waited, "a read of DATA has exactly one wait state")
    else
      `argos_check("REQ-009", "CHK_NO_WAIT", t.pready, "unexpected wait state")
    if (!t.pready) return;
    if (!listed)
      `argos_check("REQ-010", "CHK_SLVERR", t.pslverr && (t.pwrite || t.prdata == 0),
                   $sformatf("address %h: pslverr %b, data %h", t.paddr, t.pslverr, t.prdata))
    else begin
      if (t.pwrite && t.paddr inside {STATUS, DATA, DROPS})
        `argos_check("REQ-011", "CHK_RO_WRITE", !t.pslverr, "pslverr on a write to a read-only register")
      else
        `argos_check("REQ-010", "CHK_NO_ERR", !t.pslverr, $sformatf("pslverr on listed address %h", t.paddr))
      if (!t.pwrite) compare(t);
    end
  endfunction

  function void compare(evq_cycle t);
    bit    ok  = t.prdata == value(t.paddr);
    string msg = $sformatf("read of %h returned %h, expected %h", t.paddr, t.prdata, value(t.paddr));
    case (t.paddr)
      CTRL:     `argos_observe("ctrl",    "REQ-014", "CHK_CTRL",     ok, msg)
      WMARK:    `argos_observe("wmark",   "REQ-015", "CHK_WMARK",    ok, msg)
      STATUS:   `argos_observe("level",   "REQ-016", "CHK_STATUS",   ok, msg)
      IRQ_STAT:
        for (int i = 0; i < 4; i++)                      // bit by bit, so that a failure names the right rule
          `argos_observe(BITS[i], "REQ-017", "CHK_IRQ_STAT", t.prdata[i] == stat[i],
                         $sformatf("IRQ_STAT.%s is %b, expected %b", BITS[i], t.prdata[i], stat[i]))
      IRQ_EN:   `argos_observe("ien",     "REQ-018", "CHK_IRQ_EN",   ok, msg)
      DATA:     `argos_observe("queue",   "REQ-019", "CHK_DATA",     ok, msg)
      DROPS:    `argos_observe("drops",   "REQ-020", "CHK_DROPS",    ok, msg)
      default:  `argos_observe("timeout", "REQ-021", "CHK_TIMEOUT",  ok, msg)
    endcase
    if (t.in_valid && t.in_ready && t.paddr inside {STATUS, IRQ_STAT, DROPS})      // changes in the very same cycle
      `argos_check("REQ-024", "CHK_READ_BEFORE", ok, msg)
    `argos_check("REQ-022", "CHK_RESERVED", (t.prdata & reserved(t.paddr)) == 0,
                 $sformatf("reserved bits of %h read %h", t.paddr, t.prdata))
  endfunction

  static function bit [31:0] reserved(bit [7:0] a);
    case (a)
      CTRL:             return 32'hFFFF_FFF8;
      WMARK, IRQ_STAT, IRQ_EN: return 32'hFFFF_FFF0;
      STATUS:           return 32'hFFFF_FCF0;
      DATA:             return 32'h7FFF_0000;
      default:          return 32'hFFFF_FF00;
    endcase
  endfunction

  // ---- what this cycle changes: flush, then read of DATA, then input event (clause 4.1)
  function void advance(evq_cycle t);
    bit       listed = (t.paddr <= TIMEOUT) && (t.paddr[1:0] == 0);
    bit       done   = t.psel && t.penable && t.pready;
    bit       wr     = done && listed && t.pwrite;
    bit       rd     = done && listed && !t.pwrite;
    bit       flush  = wr && t.paddr == CTRL && t.pstrb[1] && t.pwdata[8];
    bit       push   = t.in_valid && t.in_ready;
    bit       popped, lost;
    bit [3:0] set, clr;
    int       level = q.size();                          // before this cycle

    bit [3:0] wmark_before = wmark;

    waited = t.psel && t.penable && !t.pready;
    if (waited) argos::ev("data_wait");
    if (done && !listed) begin
      argos::ev("bad_addr", $sformatf("%h", t.paddr));
      everything("REQ-010");
    end
    if (t.penable && !t.psel) begin                      // the master talks to another slave
      argos::ev("other_slave", $sformatf("%s %h", t.pwrite ? "wr" : "rd", t.paddr));
      everything("REQ-007");
    end
    if (flush) begin
      argos::ev("flush");
      q.delete();
      rule("REQ-023", "queue"); rule("REQ-037", "status bits"); rule("REQ-037", "drops");
    end
    if (rd && t.paddr == DATA) begin
      if (level == 0) begin
        argos::ev("pop_empty");
        set[2] = 1;
        rule("REQ-026", "queue"); rule("REQ-026", "UDF");
      end else begin
        argos::ev("pop", $sformatf("%h", q[0]));
        void'(q.pop_front());
        popped = 1;
        rule("REQ-025", "queue");
      end
    end
    if (rd && t.paddr == DROPS) begin
      argos::ev("rd_drops");
      drops = 0;
    end
    if (rd && t.paddr inside {STATUS, IRQ_STAT}) argos::ev("rd_status");
    if (push) begin
      argos::ev("push", $sformatf("%h", t.in_data));
      rule("REQ-003", "queue");
      if (q.size() == DEPTH) begin
        lost = 1;
        argos::ev("loss");
        if (mode == OVERWRITE) begin
          void'(q.pop_front());
          q.push_back(t.in_data);
          rule("REQ-029", "queue");
        end else rule("REQ-028", "queue");
        rule((rd && t.paddr == DROPS) ? "REQ-032" : "REQ-031", "drops");
        rule("REQ-031", "OVF");
        if (drops != 255) drops++;
      end else begin
        q.push_back(t.in_data);
        if (flush) rule("REQ-027", "queue");
        if (popped && level == DEPTH) begin rule("REQ-030", "queue"); rule("REQ-030", "drops"); end
      end
    end
    set[1] = lost;
    if (push && (flush || popped)) rule("REQ-023", "queue");
    if (level < DEPTH && q.size() == DEPTH) argos::fired("REQ-042", "level");

    // ageing timer
    if (en && level != 0 && timeout != 0) begin
      timer++;
      rule("REQ-039", "TMO");
      if (timer >= timeout) begin
        set[3] = 1;
        timer  = 0;
        rule("REQ-041", "TMO");
      end
    end else begin
      timer = 0;
      if (timeout != 0) rule("REQ-039", "TMO");
    end
    if (popped || flush || (wr && t.paddr == TIMEOUT && t.pstrb[0])) begin
      timer = 0;
      if (timeout != 0) rule("REQ-040", "TMO");
    end

    if (wr) registers(t, level, set, clr);
    // watermark: whatever is written in the same cycle, LEVEL passing WMARK is never missed (REQ-033)
    if (passes(level, wmark_before) || passes(level, wmark)) begin
      set[0] = 1;
      rule("REQ-033", "WM");
    end
    irq_next = |(stat & ien);
    if (wr && t.paddr == IRQ_EN && t.pstrb[0]) ien = t.pwdata[3:0];
    foreach (set[i]) begin
      if (set[i] && clr[i]) rule("REQ-036", BITS[i]);
      if (clr[i] && !set[i]) rule("REQ-035", BITS[i]);
    end
    if (set[0]) argos::ev("set_wm");
    if (set[2]) argos::ev("set_udf");
    if (set[3]) argos::ev("set_tmo");
    stat = (stat & ~clr) | set;
  endfunction

  function bit passes(int was, bit [3:0] mark);
    return mark != 0 && was < mark && q.size() >= mark;
  endfunction

  // A rule that says "nothing changes": every register read afterwards is its proof.
  function void everything(string req);
    string all[$] = '{"ctrl", "wmark", "status bits", "ien", "queue", "level", "drops", "timeout"};
    foreach (all[i]) rule(req, all[i]);
  endfunction

  // A rule that changes the queue also shows in LEVEL, and one that changes an enabled status bit shows in irq.
  function void rule(string req, string what);
    if (what == "status bits") begin
      foreach (BITS[i]) argos::fired(req, BITS[i]);
      return;
    end
    argos::fired(req, what);
    if (what == "queue") argos::fired(req, "level");
    foreach (BITS[i]) if (what == BITS[i] && ien[i]) argos::fired(req, "irq");      // and on the interrupt line
  endfunction

  function void registers(evq_cycle t, int level, ref bit [3:0] set, ref bit [3:0] clr);
    if (!t.pstrb[0]) begin
      argos::ev("wr_nostrobe");
      rule("REQ-012", (t.paddr == CTRL) ? "ctrl" : (t.paddr == WMARK) ? "wmark" : (t.paddr == IRQ_STAT) ? "status bits" :
                      (t.paddr == IRQ_EN) ? "ien" : (t.paddr == TIMEOUT) ? "timeout" : "level");
    end
    if (t.paddr == CTRL && t.pwdata[8] && !t.pstrb[1]) rule("REQ-012", "level");
    if (t.paddr inside {STATUS, DATA, DROPS}) begin
      argos::ev("wr_readonly");
      rule("REQ-011", (t.paddr == DROPS) ? "drops" : "level");
    end
    if (!t.pstrb[0]) return;
    case (t.paddr)
      CTRL: begin
        if (en && !t.pwdata[0]) begin argos::ev("disable"); rule("REQ-038", "queue"); end
        if (!en && t.pwdata[0]) argos::ev("enable");
        if (mode != mode_e'(t.pwdata[2:1])) argos::ev("wr_mode");
        en   = t.pwdata[0];
        mode = mode_e'(t.pwdata[2:1]);
        rule("REQ-014", "ctrl");
      end
      WMARK: begin
        argos::ev("wr_wmark", $sformatf("%0d", t.pwdata[3:0]));
        if (t.pwdata[3:0] == level + 1) argos::ev("wr_wmark_next");
        wmark = t.pwdata[3:0];
        rule("REQ-015", "wmark");
        if (wmark != 0 && wmark <= level) begin
          set[0] = 1;
          rule("REQ-034", "WM");
        end
      end
      IRQ_STAT: begin
        clr = t.pwdata[3:0];
        argos::ev("clr_irq", $sformatf("%b", clr));
      end
      IRQ_EN: begin
        argos::ev("wr_ien", $sformatf("%b", t.pwdata[3:0]));
        rule("REQ-018", "ien");
      end
      TIMEOUT: begin
        argos::ev("wr_timeout", $sformatf("%0d", t.pwdata[7:0]));
        timeout = t.pwdata[7:0];
        rule("REQ-021", "timeout");
      end
      default: ;
    endcase
  endfunction
endclass

class evq_env extends uvm_env;
  apb_agent      apb;
  str_agent      str;
  evq_monitor    mon;
  evq_scoreboard scbd;
  `uvm_component_utils(evq_env)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    apb  = apb_agent::type_id::create("apb", this);
    str  = str_agent::type_id::create("str", this);
    mon  = evq_monitor::type_id::create("mon", this);
    scbd = evq_scoreboard::type_id::create("scbd", this);
  endfunction
  virtual function void connect_phase(uvm_phase phase);
    mon.ap.connect(scbd.analysis_export);
  endfunction
endclass
