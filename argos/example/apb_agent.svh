class apb_item extends uvm_sequence_item;
  rand bit [7:0]  addr;
  rand bit        write;
  rand bit [31:0] data;                     // written, or read back
  rand bit [3:0]  strb;
  bit             other;                    // the transfer is for another slave: penable is shared, psel stays low
  bit             err, aborted;             // aborted: a reset cut the access short
  `uvm_object_utils(apb_item)
  function new(string name = "apb_item"); super.new(name); endfunction
  virtual function string convert2string();
    return $sformatf("%s %02h %08h strb=%b err=%b", write ? "wr" : "rd", addr, data, strb, err);
  endfunction
endclass

class apb_cfg extends uvm_object;
  uvm_active_passive_enum active = UVM_ACTIVE;
  int                     max_wait = 64;    // cycles without pready before the driver gives up
  `uvm_object_utils(apb_cfg)
  function new(string name = "apb_cfg"); super.new(name); endfunction
endclass

class apb_driver extends uvm_driver #(apb_item);
  virtual apb_if vif;
  apb_cfg        cfg;
  `uvm_component_utils(apb_driver)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual apb_if)::get(this, "", "vif", vif)) `uvm_fatal("NOVIF", "apb_if not set")
  endfunction

  virtual task run_phase(uvm_phase phase);
    forever begin
      seq_item_port.get_next_item(req);
      access(req);
      seq_item_port.item_done();
    end
  endtask

  // Accesses can follow each other with no idle cycle.
  virtual task access(apb_item it);
    int waited = 0;
    if (!vif.rst_n) @(posedge vif.rst_n);
    vif.psel   <= !it.other;
    vif.pwrite <= it.write;
    vif.paddr  <= it.addr;
    vif.pwdata <= it.write ? it.data : $urandom;
    vif.pstrb  <= it.write ? it.strb : 4'b0;
    @(posedge vif.clk);
    it.aborted  = !vif.rst_n;                 // the master goes back to idle with the reset, like the slave
    vif.penable <= !it.aborted;
    while (!it.aborted) begin
      @(posedge vif.clk);
      it.aborted = !vif.rst_n;
      if (vif.pready || it.other) break;
      if (waited++ > cfg.max_wait) begin
        `uvm_error("APB_HANG", {"no pready for ", it.convert2string()})
        break;
      end
    end
    if (!it.write) it.data = vif.prdata;
    it.err = vif.pslverr;
    vif.psel    <= 0;
    vif.penable <= 0;
  endtask
endclass

class apb_monitor extends uvm_monitor;
  virtual apb_if vif;
  uvm_analysis_port #(apb_item) ap;
  `uvm_component_utils(apb_monitor)
  function new(string name, uvm_component parent); super.new(name, parent); ap = new("ap", this); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual apb_if)::get(this, "", "vif", vif)) `uvm_fatal("NOVIF", "apb_if not set")
  endfunction
  virtual task run_phase(uvm_phase phase);
    forever begin
      @(posedge vif.clk);
      if (vif.rst_n && vif.psel && vif.penable && vif.pready) begin
        apb_item it = apb_item::type_id::create("it");
        it.addr  = vif.paddr;
        it.write = vif.pwrite;
        it.data  = vif.pwrite ? vif.pwdata : vif.prdata;
        it.strb  = vif.pstrb;
        it.err   = vif.pslverr;
        ap.write(it);
      end
    end
  endtask
endclass

class apb_agent extends uvm_agent;
  apb_cfg                    cfg;
  apb_driver                 drv;
  uvm_sequencer #(apb_item)  sqr;
  apb_monitor                mon;
  `uvm_component_utils(apb_agent)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(apb_cfg)::get(this, "", "cfg", cfg)) cfg = apb_cfg::type_id::create("cfg");
    mon = apb_monitor::type_id::create("mon", this);
    if (cfg.active == UVM_ACTIVE) begin
      drv     = apb_driver::type_id::create("drv", this);
      drv.cfg = cfg;
      sqr     = uvm_sequencer#(apb_item)::type_id::create("sqr", this);
    end
  endfunction
  virtual function void connect_phase(uvm_phase phase);
    if (drv != null) drv.seq_item_port.connect(sqr.seq_item_export);
  endfunction
endclass
