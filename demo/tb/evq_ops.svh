// The operations: what the outside world can do to the queue. The crossing engine combines them two by two and
// three by three, with every offset. Each one is named after the event it causes at the pins.
typedef class evq_crosser;

class apb_seq extends uvm_sequence #(apb_item);
  `uvm_object_utils(apb_seq)
  bit [7:0] addr; bit write, other; bit [31:0] data; bit [3:0] strb = '1;
  function new(string name = "apb_seq"); super.new(name); endfunction
  virtual task body();
    req = apb_item::type_id::create("req");
    start_item(req);
    req.addr = addr; req.write = write; req.data = data; req.strb = strb; req.other = other;
    finish_item(req);
    data = req.data;
  endtask
endclass

class str_seq extends uvm_sequence #(str_item);
  `uvm_object_utils(str_seq)
  int beats = 1, patience = 20, gap = 0;
  function new(string name = "str_seq"); super.new(name); endfunction
  virtual task body();
    repeat (beats) begin
      req = str_item::type_id::create("req");
      start_item(req);
      req.data = $urandom; req.patience = patience;
      finish_item(req);
    end
  endtask
endclass

virtual class evq_op extends argos_op;
  evq_crosser x;
  function new(string name = "evq_op", string causes = ""); super.new(name, causes); endfunction
  task wr(bit [7:0] a, bit [31:0] d, bit [3:0] s = 4'hF);
    apb_seq q = apb_seq::type_id::create("q");
    q.addr = a; q.write = 1; q.data = d; q.strb = s;
    q.start(x.apb);
  endtask
  task rd(bit [7:0] a);
    apb_seq q = apb_seq::type_id::create("q");
    q.addr = a; q.write = 0;
    q.start(x.apb);
  endtask
  task other(bit [7:0] a);
    apb_seq q = apb_seq::type_id::create("q");
    q.addr = a; q.write = $urandom; q.data = $urandom; q.other = 1;
    q.start(x.apb);
  endtask
  task push(int n, int patience = 20);
    str_seq q = str_seq::type_id::create("q");
    q.beats = n; q.patience = patience;
    if (n > 0) q.start(x.str);
  endtask
  task flush();
    wr(0, ctrl(x.scbd.en, x.scbd.mode, 1), ($urandom_range(3) == 0) ? 4'b0010 : 4'hF);
  endtask
  // After a reset EN is already 0: switch it on first, so that switching off means something
  task off();
    if (!x.scbd.en) wr(0, ctrl(1, x.scbd.mode));
    wr(0, ctrl(0, x.scbd.mode));
  endtask
  task flush_and_push();                                  // the event may fall in the cycle of the flush
    fork
      flush();
      begin
        x.clocks($urandom_range(0, 3));
        push(1);
      end
    join
  endtask
  task clear_status();
    wr(4, 0);
    wr('h0C, 32'hF);
  endtask
  task bad();
    if ($urandom_range(1)) wr(8'h20 + 8'($urandom_range(223)), $urandom);
    else rd(8'(4 * $urandom_range(7) + $urandom_range(1, 3)));
  endtask
  // CTRL as the design holds it, taken from the model
  function bit [31:0] ctrl(bit en, bit [1:0] mode, bit flush = 0);
    return {23'b0, flush, 5'b0, mode, en};
  endfunction
endclass

`define EVQ_OP(NAME, BEFORE, BODY) `EVQ_WAY(NAME, NAME, BEFORE, BODY)
`define EVQ_WAY(NAME, CAUSES, BEFORE, BODY) \
class op_``NAME extends evq_op; \
  function new(); super.new(`"NAME`", `"CAUSES`"); endfunction \
  virtual task prepare(); BEFORE endtask \
  virtual task run(); BODY endtask \
endclass

`EVQ_OP(push,        ,                                       push($urandom_range(3) ? 1 : $urandom_range(2, 5));)
`EVQ_OP(pop,         if (x.scbd.q.size() == 0) push(1);,     rd(evq_scoreboard::DATA);)
`EVQ_OP(pop_empty,   if (x.scbd.q.size() != 0) flush();,     rd(evq_scoreboard::DATA);)
`EVQ_OP(flush,       ,                                       flush();)
`EVQ_OP(wr_mode,     ,                                       wr(0, ctrl(x.scbd.en, x.scbd.mode + 2'($urandom_range(1, 3))));)
`EVQ_OP(disable,     if (!x.scbd.en) wr(0, ctrl(1, x.scbd.mode));, off();)
`EVQ_OP(enable,      if (x.scbd.en) off();,                  wr(0, ctrl(1, x.scbd.mode));)
`EVQ_OP(wr_wmark,    ,                                       wr(4, ($urandom_range(2) == 0) ? $urandom : x.near_level());)
`EVQ_OP(wr_ien,      ,                                       wr('h10, $urandom);)
`EVQ_OP(wr_timeout,  ,                                       wr('h1C, x.some_timeout());)
`EVQ_OP(clr_irq,     ,                                       wr('h0C, ($urandom_range(2) == 0) ? $urandom : 32'hF);)
`EVQ_OP(rd_drops,    ,                                       rd(evq_scoreboard::DROPS);)
`EVQ_OP(rd_status,   ,                                       rd($urandom_range(1) ? evq_scoreboard::STATUS : evq_scoreboard::IRQ_STAT);)
`EVQ_OP(rd_config,   ,                                       rd(4 * $urandom_range(7));)
`EVQ_OP(wr_nostrobe, ,                                       wr(4 * $urandom_range(7), $urandom, 4'($urandom) & 4'b1100);)
`EVQ_OP(wr_readonly, ,                                       wr(($urandom_range(2) == 0) ? 8'h08 : $urandom_range(1) ? 8'h14 : 8'h18, $urandom);)
// Several effects of one single write to CTRL
`EVQ_WAY(off_and_flush, disable, if (!x.scbd.en) wr(0, ctrl(1, x.scbd.mode));, wr(0, ctrl(0, x.scbd.mode, 1));)
`EVQ_WAY(mode_and_flush, wr_mode, ,                          wr(0, ctrl(x.scbd.en, x.scbd.mode + 2'($urandom_range(1, 3)), 1));)
// Back to back, with something in between
`EVQ_WAY(off_and_on,  enable, ,                              off(); wr(0, ctrl(1, x.scbd.mode));)
`EVQ_WAY(refill_and_read, pop, ,                             fork push(1); rd(evq_scoreboard::DATA); join)
`EVQ_WAY(flush_and_read, pop_empty, ,                        flush(); rd(evq_scoreboard::DATA);)
`EVQ_WAY(wmark_two_above, wr_wmark_next, clear_status();,    wr(4, (x.scbd.q.size() < 11) ? x.scbd.q.size() + 2 : 0);)
`EVQ_WAY(wmark_raise, wr_wmark_next, ,                       wr(4, (x.scbd.q.size() < 11) ? x.scbd.q.size() + 2 : 0);)
`EVQ_WAY(tmo_after_read, set_tmo, flush(); wr('h1C, 1);,     fork rd(evq_scoreboard::DATA); begin x.clocks($urandom_range(0, 3)); push(1); end join)
`EVQ_WAY(data_read,   data_wait, ,                           rd(evq_scoreboard::DATA);)
`EVQ_OP(bad_addr,    ,                                       bad();)
`EVQ_OP(other_slave, ,                                       other(4 * $urandom_range(7));)
// The value matters as much as the moment: a watermark just above the level, reached by the next event
`EVQ_OP(wr_wmark_next, clear_status();,                      wr(4, (x.scbd.q.size() < 12) ? x.scbd.q.size() + 1 : 0);)
`EVQ_WAY(wm_by_push,  set_wm,  wr(4, (x.scbd.q.size() < 12) ? x.scbd.q.size() + 1 : 0);, push(1);)
`EVQ_WAY(wm_by_write, set_wm,  if (x.scbd.q.size() == 0) push(1);, wr(4, $urandom_range(1, x.scbd.q.size()));)
`EVQ_WAY(wm_at_start, set_wm,  ,                             wr(0, ctrl(1, 0)); fork push(1); wr(4, 1); join)
`EVQ_WAY(tmo_by_write, set_tmo, if (x.scbd.q.size() == 0) push(1);, wr('h1C, $urandom_range(1, 6));)
`EVQ_WAY(tmo_after_flush, set_tmo, wr('h1C, $urandom_range(1, 2)); push(2);, flush_and_push();)
`EVQ_OP(reset,       ,                                       x.reset($urandom_range(1, 3)); if ($urandom_range(1)) x.look();)

// Starting states: the level of the queue, reached with a legal sequence whatever was there before
class start_fill extends evq_op;
  int level;
  function new(int level); super.new($sformatf("fill_%0d", level)); this.level = level; endfunction
  virtual task run();
    if (!x.scbd.en && $urandom_range(7)) wr(0, ctrl(1, x.scbd.mode));       // sometimes stay disabled
    if (x.scbd.q.size() > level) wr(0, ctrl(1, x.scbd.mode, 1));
    push(level - x.scbd.q.size());
    x.look();
  endtask
endclass

// A full queue that has already lost events: DROPS and OVF are not 0
class start_lossy extends evq_op;
  function new(); super.new("lossy"); endfunction
  virtual task run();
    wr(0, ctrl(1, $urandom_range(1, 2)));
    push(12 - x.scbd.q.size() + $urandom_range(1, 5));
  endtask
endclass

class evq_crosser extends argos_crosser;
  uvm_sequencer #(apb_item) apb;
  uvm_sequencer #(str_item) str;
  evq_scoreboard            scbd;
  virtual evq_rst_if        rst;

  function new(string name = "evq_crosser");
    super.new(name);
  endfunction

  function void put(evq_op o); o.x = this; add(o); endfunction
  function void put_start(evq_op o); o.x = this; add_start(o); endfunction

  function void setup();
    op_push a = new(); op_pop b = new(); op_pop_empty c = new(); op_flush d = new(); op_wr_mode e = new();
    op_disable f = new(); op_enable g = new(); op_wr_wmark h = new(); op_wr_ien i = new(); op_wr_timeout j = new();
    op_clr_irq k = new(); op_rd_drops l = new(); op_rd_status m = new(); op_rd_config n = new();
    op_wr_nostrobe o = new(); op_wr_readonly p = new(); op_bad_addr r = new(); op_reset s = new();
    op_other_slave t = new(); op_wm_by_push u = new(); op_tmo_by_write v = new(); op_wr_wmark_next w = new();
    op_off_and_flush ae = new(); op_mode_and_flush af = new(); op_off_and_on ag = new(); op_refill_and_read ah = new();
    op_flush_and_read ai = new(); op_wmark_two_above aj = new(); op_wmark_raise ak = new(); op_tmo_after_read al = new();
    op_data_read ad = new(); start_lossy lossy = new();
    op_wm_by_write aa = new(); op_wm_at_start ab = new(); op_tmo_after_flush ac = new();
    int levels[6] = '{0, 1, 5, 10, 11, 12};
    put(a); put(b); put(c); put(d); put(e); put(f); put(g); put(h); put(i); put(j); put(k); put(l); put(m); put(n);
    put(o); put(p); put(r); put(s); put(t); put(u); put(v);
    put(w); put(aa); put(ab); put(ac); put(ad);
    put(ae); put(af); put(ag); put(ah); put(ai); put(aj); put(ak); put(al);
    put_start(lossy);
    foreach (levels[i]) begin
      start_fill f0 = new(levels[i]);
      put_start(f0);
    end
  endfunction

  virtual task clocks(int n);
    repeat (n) @(posedge rst.clk);
  endtask

  // Values that matter: around the current level, and short enough to expire during the test
  function bit [31:0] near_level();
    int v = scbd.q.size() + int'($urandom_range(3)) - 1;
    return (v < 0) ? 0 : v;
  endfunction
  function bit [31:0] some_timeout();
    randcase
      1: return 0;
      3: return $urandom_range(1, 4);
      3: return $urandom_range(5, 40);
      1: return $urandom_range(41, 255);
    endcase
  endfunction

  task reset(int n);
    if ($urandom_range(1)) #($urandom_range(1, 9));       // the reset is asynchronous
    rst.rst_n = 0;
    clocks(n);
    rst.rst_n <= 1;
    clocks(1);
  endtask

  // Read back what the last operations may have changed
  task look();
    bit [7:0] a[$] = '{8'h08, 8'h0C, 8'h18, 8'h00, 8'h04, 8'h10, 8'h1C};
    apb_seq q;
    a.shuffle();
    foreach (a[i]) if ($urandom_range(3)) begin
      q = apb_seq::type_id::create("q");
      q.addr = a[i]; q.write = 0;
      q.start(apb);
    end
  endtask
endclass
