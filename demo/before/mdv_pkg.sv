// A conventional coverage-driven environment: transaction-level scoreboard, functional coverage from the plan,
// directed and random tests. It reaches 100 % of its functional coverage. It is here to be compared with.
`include "uvm_macros.svh"
package mdv_pkg;
  import uvm_pkg::*;
  `include "apb_agent.svh"
  `include "str_agent.svh"

  localparam bit [7:0] CTRL = 'h00, WMARK = 'h04, STATUS = 'h08, IRQ_STAT = 'h0C, IRQ_EN = 'h10, DATA = 'h14,
                       DROPS = 'h18, TIMEOUT = 'h1C;

  `uvm_analysis_imp_decl(_apb)
  `uvm_analysis_imp_decl(_str)

  class mdv_scoreboard extends uvm_scoreboard;
    `uvm_component_utils(mdv_scoreboard)
    uvm_analysis_imp_apb #(apb_item, mdv_scoreboard) apb_imp;
    uvm_analysis_imp_str #(str_item, mdv_scoreboard) str_imp;
    bit [15:0] q[$];
    bit        en;
    bit [1:0]  mode;
    bit [3:0]  wmark, ien;
    bit [2:0]  stat;                                      // TMO is checked by its own test
    bit [7:0]  timeout;
    int        drops, compared;

    // coverage from the verification plan
    int cv_level, cv_mode, cv_drops, cv_wmark, cv_timeout, cv_flush_level;
    bit [7:0] cv_addr;
    bit cv_wr, cv_err, cv_full;
    bit [3:0] cv_stat;
    covergroup cg_queue;
      level: coverpoint cv_level { bins empty = {0}; bins one = {1}; bins mid = {[2:10]}; bins almost = {11}; bins full = {12}; }
      mode:  coverpoint cv_mode  { bins block = {0}; bins drop = {1}; bins overwrite = {2}; bins reserved = {3}; }
      full:  coverpoint cv_full  { bins no = {0}; bins yes = {1}; }
      mode_x_full: cross mode, full {
        ignore_bins refused = binsof(full.yes) && (binsof(mode.block) || binsof(mode.reserved));   // back-pressure
      }
    endgroup
    covergroup cg_reg;
      addr:   coverpoint cv_addr { bins r[] = {0, 4, 8, 'hC, 'h10, 'h14, 'h18, 'h1C}; }
      write:  coverpoint cv_wr   { bins rd = {0}; bins wr = {1}; }
      addr_x_write: cross addr, write;
    endgroup
    covergroup cg_err;
      err: coverpoint cv_err { bins ok = {0}; bins slverr = {1}; }
    endgroup
    covergroup cg_irq;
      wm:  coverpoint cv_stat[0] { bins clr = {0}; bins set = {1}; }
      ovf: coverpoint cv_stat[1] { bins clr = {0}; bins set = {1}; }
      udf: coverpoint cv_stat[2] { bins clr = {0}; bins set = {1}; }
      tmo: coverpoint cv_stat[3] { bins clr = {0}; bins set = {1}; }
    endgroup
    covergroup cg_cfg;
      wmark:   coverpoint cv_wmark   { bins off = {0}; bins one = {1}; bins mid = {[2:11]}; bins top = {12}; }
      timeout: coverpoint cv_timeout { bins off = {0}; bins short_t = {[1:20]}; bins long_t = {[21:255]}; }
    endgroup
    covergroup cg_flush;
      at: coverpoint cv_flush_level { bins empty = {0}; bins mid = {[1:11]}; bins full = {12}; }
    endgroup
    covergroup cg_drops;
      n: coverpoint cv_drops { bins none = {0}; bins some = {[1:254]}; bins top = {255}; }
    endgroup

    function new(string name, uvm_component parent);
      super.new(name, parent);
      apb_imp = new("apb_imp", this);
      str_imp = new("str_imp", this);
      cg_queue = new(); cg_reg = new(); cg_err = new(); cg_irq = new(); cg_cfg = new(); cg_flush = new(); cg_drops = new();
    endfunction

    function void reset();
      q.delete(); en = 0; mode = 0; wmark = 0; ien = 0; stat = 0; timeout = 0; drops = 0;
    endfunction

    function void expect_eq(string what, bit [31:0] got, bit [31:0] exp);
      compared++;
      if (got !== exp) `uvm_error("SCBD_MISMATCH", $sformatf("%s: got %h, expected %h", what, got, exp))
    endfunction

    // accepted events are applied after the APB access of the same cycle, as clause 4.1 requires
    function void write_str(str_item it);
      fork
        begin
          uvm_wait_for_nba_region();
          push(it.data);
        end
      join_none
    endfunction

    function void push(bit [15:0] d);
      cv_full = q.size() == 12;
      if (q.size() == 12) begin
        stat[1] = 1;
        if (drops < 255) drops++;
        if (mode == 2) begin
          void'(q.pop_front());
          q.push_back(d);
        end
      end else begin
        q.push_back(d);
        if (wmark != 0 && q.size() == wmark) stat[0] = 1;
      end
      cv_level = q.size(); cv_mode = mode; cg_queue.sample();
    endfunction

    function void write_apb(apb_item it);
      cv_addr = it.addr; cv_wr = it.write; cg_reg.sample();
      cv_err = it.err; cg_err.sample();
      if (it.addr > TIMEOUT || it.addr[1:0] != 0) begin
        expect_eq("pslverr", it.err, 1);
        return;
      end
      if (it.write) begin
        case (it.addr)
          CTRL: begin
            if (it.strb[0]) {mode, en} = it.data[2:0];
            if (it.strb[1] && it.data[8]) begin
              cv_flush_level = q.size(); cg_flush.sample();
              q.delete();
            end
          end
          WMARK: if (it.strb[0]) begin
            wmark = it.data[3:0];
            if (wmark != 0 && q.size() >= wmark) stat[0] = 1;
          end
          IRQ_EN:   if (it.strb[0]) ien = it.data[3:0];
          IRQ_STAT: if (it.strb[0]) stat &= ~it.data[2:0];
          TIMEOUT:  if (it.strb[0]) timeout = it.data[7:0];
          default: ;
        endcase
        cv_wmark = wmark; cv_timeout = timeout; cg_cfg.sample();
      end else begin
        case (it.addr)
          CTRL:     expect_eq("CTRL", it.data, {mode, en});
          WMARK:    expect_eq("WMARK", it.data, wmark);
          STATUS:   expect_eq("STATUS", it.data, {q.size() == 12, q.size() == 0, 4'b0, 4'(q.size())});
          IRQ_STAT: begin
            expect_eq("IRQ_STAT", it.data[2:0], stat);
            cv_stat = it.data[3:0]; cg_irq.sample();
          end
          IRQ_EN:   expect_eq("IRQ_EN", it.data, ien);
          TIMEOUT:  expect_eq("TIMEOUT", it.data, timeout);
          DATA:
            if (q.size() == 0) begin
              expect_eq("DATA empty", it.data, 0);
              stat[2] = 1;
            end else begin
              expect_eq("DATA", it.data, {1'b1, 15'b0, q.pop_front()});
              cv_level = q.size(); cv_full = 0; cg_queue.sample();
            end
          DROPS: begin
            expect_eq("DROPS", it.data, drops);
            cv_drops = drops; cg_drops.sample();
            drops = 0;
          end
          default: ;
        endcase
      end
    endfunction

    function real coverage();
      return (cg_queue.get_inst_coverage() + cg_reg.get_inst_coverage() + cg_err.get_inst_coverage() +
              cg_irq.get_inst_coverage() + cg_cfg.get_inst_coverage() + cg_flush.get_inst_coverage() +
              cg_drops.get_inst_coverage()) / 7.0;
    endfunction

    virtual function void report_phase(uvm_phase phase);
      `uvm_info("SCBD", $sformatf("%0d comparisons, functional coverage of this test %0.1f %%", compared, coverage()), UVM_LOW)
      if (compared == 0) `uvm_error("SCBD_NOTHING", "nothing was compared")
    endfunction
  endclass

  class mdv_env extends uvm_env;
    apb_agent apb; str_agent str; mdv_scoreboard scbd;
    `uvm_component_utils(mdv_env)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual function void build_phase(uvm_phase phase);
      apb  = apb_agent::type_id::create("apb", this);
      str  = str_agent::type_id::create("str", this);
      scbd = mdv_scoreboard::type_id::create("scbd", this);
    endfunction
    virtual function void connect_phase(uvm_phase phase);
      apb.mon.ap.connect(scbd.apb_imp);
      str.mon.ap.connect(scbd.str_imp);
    endfunction
  endclass

  class reg_seq extends uvm_sequence #(apb_item);
    `uvm_object_utils(reg_seq)
    apb_item it;
    function new(string name = "reg_seq"); super.new(name); endfunction
    task access(uvm_sequencer #(apb_item) s, bit wr, bit [7:0] a, bit [31:0] d, bit [3:0] strb);
      it = apb_item::type_id::create("it");
      start_item(it, -1, s);
      it.write = wr; it.addr = a; it.data = d; it.strb = strb;
      finish_item(it);
    endtask
  endclass

  class push_seq extends uvm_sequence #(str_item);
    `uvm_object_utils(push_seq)
    function new(string name = "push_seq"); super.new(name); endfunction
    task send(uvm_sequencer #(str_item) s, bit [15:0] d, int patience = 0);
      str_item it = str_item::type_id::create("it");
      start_item(it, -1, s);
      it.data = d; it.patience = patience;
      finish_item(it);
    endtask
  endclass

  class mdv_base_test extends uvm_test;
    `uvm_component_utils(mdv_base_test)
    mdv_env env; virtual evq_rst_if rst; reg_seq r; push_seq p;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual function void build_phase(uvm_phase phase);
      env = mdv_env::type_id::create("env", this);
      if (!uvm_config_db#(virtual evq_rst_if)::get(this, "", "rst", rst)) `uvm_fatal("NOVIF", "rst")
      r = new("r"); p = new("p");
    endfunction
    task wr(bit [7:0] a, bit [31:0] d, bit [3:0] s = 4'hF); r.access(env.apb.sqr, 1, a, d, s); endtask
    task rd(bit [7:0] a, output bit [31:0] d); r.access(env.apb.sqr, 0, a, 0, 0); d = r.it.data; endtask
    task look(bit [7:0] a); bit [31:0] d; rd(a, d); endtask
    task push(int n = 1, int patience = 0); repeat (n) p.send(env.str.sqr, $urandom, patience); clks(2); endtask
    task clks(int n); repeat (n) @(posedge rst.clk); endtask
    task reset();
      rst.rst_n <= 0; clks(4); rst.rst_n <= 1; clks(2);
      env.scbd.reset();
    endtask
    task irq_is(bit v, string why);
      clks(3);
      if (env.apb.mon.vif.irq !== v) `uvm_error("IRQ_PIN", {"wrong irq level: ", why})
    endtask
    virtual task body(); endtask
    virtual task run_phase(uvm_phase phase);
      phase.raise_objection(this);
      reset();
      body();
      clks(10);
      look(STATUS); look(IRQ_STAT); look(DROPS);
      phase.drop_objection(this);
    endtask
  endclass

  class mdv_reg_test extends mdv_base_test;
    `uvm_component_utils(mdv_reg_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      for (int a = 0; a <= 'h1C; a += 4) look(a);                  // reset values
      for (int a = 0; a <= 'h1C; a += 4) begin
        wr(a, $urandom & 32'hFFFF_FEFF); look(a);
        wr(a, 32'h0); look(a);
      end
      wr(WMARK, 32'h7, 4'b1110); look(WMARK);                       // byte strobe off
      wr('h40, 1); look('h40);                                      // unmapped address
    endtask
  endclass

  class mdv_fifo_test extends mdv_base_test;
    `uvm_component_utils(mdv_fifo_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      for (int m = 0; m < 4; m++) begin
        wr(CTRL, 32'h1 | (m << 1));
        push(12); look(STATUS);
        if (m == 1 || m == 2) begin push(5); look(IRQ_STAT); look(DROPS); wr(IRQ_STAT, 2); look(IRQ_STAT); end
        else push(1, 5);                                            // refused by back-pressure
        repeat (13) look(DATA);                                     // the last read underflows
        look(IRQ_STAT); wr(IRQ_STAT, 4); look(IRQ_STAT); look(STATUS);
      end
      wr(CTRL, 32'h3); push(12 + 260); look(DROPS); look(DROPS);    // saturation
    endtask
  endclass

  class mdv_irq_test extends mdv_base_test;
    `uvm_component_utils(mdv_irq_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      int levels[4] = '{1, 5, 11, 12};
      wr(CTRL, 1); wr(IRQ_EN, 1);
      foreach (levels[i]) begin
        wr(WMARK, levels[i]);
        push(levels[i] - 1); look(IRQ_STAT); irq_is(0, "below the watermark");
        push(1); look(IRQ_STAT); irq_is(1, "watermark reached");
        wr(IRQ_STAT, 1); look(IRQ_STAT); irq_is(0, "after the clear");
        repeat (levels[i]) look(DATA);
      end
      push(6); wr(WMARK, 3); look(IRQ_STAT); irq_is(1, "watermark written below the level");
      wr(IRQ_EN, 0); irq_is(0, "masked"); wr(IRQ_STAT, 1); wr(WMARK, 0);
      wr(IRQ_EN, 4); repeat (7) look(DATA); irq_is(1, "underflow"); wr(IRQ_STAT, 4);
      wr(CTRL, 3); wr(IRQ_EN, 2); push(13); irq_is(1, "overflow"); wr(IRQ_STAT, 2); irq_is(0, "overflow cleared");
    endtask
  endclass

  class mdv_flush_test extends mdv_base_test;
    `uvm_component_utils(mdv_flush_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      int levels[4] = '{0, 1, 7, 12};
      wr(CTRL, 1);
      foreach (levels[i]) begin
        push(levels[i]); wr(CTRL, 32'h101); look(STATUS); look(CTRL);
        push(3); repeat (3) look(DATA);
      end
      push(4); wr(CTRL, 0); push(1, 5); look(STATUS); repeat (4) look(DATA); wr(CTRL, 1);   // disabled
    endtask
  endclass

  class mdv_timeout_test extends mdv_base_test;
    `uvm_component_utils(mdv_timeout_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      int limits[3] = '{12, 60, 200};
      bit [31:0] d;
      wr(CTRL, 1); wr(IRQ_EN, 8);
      foreach (limits[i]) begin
        wr(TIMEOUT, limits[i]); push(1);
        clks(limits[i] - 10); rd(IRQ_STAT, d);
        if (d[3]) `uvm_error("TMO_EARLY", $sformatf("TMO set before %0d cycles", limits[i]))
        clks(20); rd(IRQ_STAT, d);
        if (!d[3]) `uvm_error("TMO_LATE", $sformatf("TMO not set after %0d cycles", limits[i]))
        irq_is(1, "timeout");
        look(DATA); wr(TIMEOUT, 0); wr(IRQ_STAT, 8); irq_is(0, "timeout cleared");
      end
    endtask
  endclass

  // Everything at random on both interfaces at once
  class mdv_random_test extends mdv_base_test;
    `uvm_component_utils(mdv_random_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    virtual task body();
      wr(CTRL, 1 | ($urandom_range(3) << 1));
      wr(WMARK, $urandom_range(15)); wr(IRQ_EN, $urandom);
      fork
        repeat (150) begin
          p.send(env.str.sqr, $urandom, 20);
          clks($urandom_range(12));
        end
        repeat (150) begin
          clks($urandom_range(10));
          randcase
            60: look(DATA);
            10: look(STATUS);
            10: look(IRQ_STAT);
             8: wr(IRQ_STAT, $urandom);
             5: look(DROPS);
             4: wr(WMARK, $urandom_range(15));
             2: wr(CTRL, 1 | ($urandom_range(3) << 1));
             1: wr(CTRL, 32'h101);
          endcase
        end
      join
    endtask
  endclass
endpackage
