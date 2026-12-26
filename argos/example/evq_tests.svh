class evq_base_test extends uvm_test;
  `uvm_component_utils(evq_base_test)
  evq_env            env;
  evq_crosser        x;
  virtual evq_rst_if rst;
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    env = evq_env::type_id::create("env", this);
    if (!uvm_config_db#(virtual evq_rst_if)::get(this, "", "rst", rst)) `uvm_fatal("NOVIF", "rst")
  endfunction
  virtual function void connect_phase(uvm_phase phase);
    x = new("x");
    x.apb = env.apb.sqr; x.str = env.str.sqr; x.scbd = env.scbd; x.rst = rst;
    x.setup();
  endfunction
  virtual task body(); endtask
  virtual task run_phase(uvm_phase phase);
    phase.raise_objection(this);
    x.reset(3);
    body();
    x.clocks(5);
    x.look(); x.look();                                   // what the last operations did must show
    repeat (14) x.ops["pop"].run();
    x.look();
    phase.drop_objection(this);
  endtask
  virtual function void report_phase(uvm_phase phase);
    argos::finish();
  endfunction
endclass

// Pairs and triples of operations with a controlled offset, from every level of the queue
class evq_cross_test extends evq_base_test;
  `uvm_component_utils(evq_cross_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual task body();
    x.ops["wr_mode"].run();
    x.ops["wr_timeout"].run();
    x.ops["wr_wmark"].run();
    x.ops["wr_ien"].run();
    x.go(120);
  endtask
endclass

// Sustained traffic: both interfaces busy, the configuration changes underneath
class evq_traffic_test extends evq_base_test;
  `uvm_component_utils(evq_traffic_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual task body();
    int in_gap = $urandom_range(6), out_gap = $urandom_range(12);
    x.ops["wr_mode"].run();
    x.ops["enable"].run();
    x.ops["wr_ien"].run();
    x.ops["wr_wmark"].run();
    fork
      repeat (300) begin
        x.ops["push"].run();
        x.clocks($urandom_range(in_gap));
      end
      repeat (220) begin
        randcase
          50: x.ops["pop"].run();
          20: x.ops["rd_status"].run();
           8: x.ops["clr_irq"].run();
           6: x.ops["rd_drops"].run();
           4: x.ops["wr_wmark"].run();
           4: x.ops["wr_timeout"].run();
           3: x.ops["flush"].run();
           2: x.ops["wr_mode"].run();
           2: x.ops["rd_config"].run();
        endcase
        x.clocks($urandom_range(out_gap));
      end
    join
  endtask
endclass

// Long runs: what only shows after many events (DROPS saturates, the timer counts to its end)
class evq_long_test extends evq_base_test;
  `uvm_component_utils(evq_long_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual task body();
    op_rd_config c = new();
    x.ops["enable"].run();
    x.starts["fill_12"].run();
    c.x = x;
    c.wr(0, 32'h1 | ($urandom_range(1, 2) << 1));
    c.push(250);
    x.look();
    x.starts["fill_12"].run();
    repeat (6) begin
      c.push($urandom_range(40, 60));
      if ($urandom_range(2) == 0) x.ops["rd_status"].run();
    end
    fork
      c.push(4);
      x.ops["rd_drops"].run();
    join
    x.look();
    c.wr('h10, 32'hF);
    repeat (2) begin
      c.wr('h1C, $urandom_range(200, 255));
      c.wr('h0C, 32'hF);
      x.clocks($urandom_range(180, 260));
      x.look();
    end
  endtask
endclass
