class str_item extends uvm_sequence_item;
  rand bit [15:0] data;
  rand int        patience;                 // cycles valid is held before the driver gives up, 0 for no limit
  bit             taken;
  constraint c_patience { patience == 0; }
  `uvm_object_utils(str_item)
  function new(string name = "str_item"); super.new(name); endfunction
  virtual function string convert2string(); return $sformatf("%04h", data); endfunction
endclass

class str_driver extends uvm_driver #(str_item);
  virtual str_if vif;
  `uvm_component_utils(str_driver)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual str_if)::get(this, "", "vif", vif)) `uvm_fatal("NOVIF", "str_if not set")
  endfunction
  virtual task run_phase(uvm_phase phase);
    forever begin
      int held = 0;
      seq_item_port.get_next_item(req);
      vif.valid <= 1;
      vif.data  <= req.data;
      do begin
        @(posedge vif.clk);
        req.taken = vif.rst_n && vif.ready;
        held++;
      end while (!req.taken && (req.patience == 0 || held < req.patience));
      vif.valid <= 0;
      seq_item_port.item_done();
    end
  endtask
endclass

class str_monitor extends uvm_monitor;
  virtual str_if vif;
  uvm_analysis_port #(str_item) ap;
  `uvm_component_utils(str_monitor)
  function new(string name, uvm_component parent); super.new(name, parent); ap = new("ap", this); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual str_if)::get(this, "", "vif", vif)) `uvm_fatal("NOVIF", "str_if not set")
  endfunction
  virtual task run_phase(uvm_phase phase);
    forever begin
      @(posedge vif.clk);
      if (vif.rst_n && vif.valid && vif.ready) begin
        str_item it = str_item::type_id::create("it");
        it.data = vif.data;
        ap.write(it);
      end
    end
  endtask
endclass

class str_agent extends uvm_agent;
  str_driver                drv;
  uvm_sequencer #(str_item) sqr;
  str_monitor               mon;
  `uvm_component_utils(str_agent)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    mon = str_monitor::type_id::create("mon", this);
    if (get_is_active() == UVM_ACTIVE) begin
      drv = str_driver::type_id::create("drv", this);
      sqr = uvm_sequencer#(str_item)::type_id::create("sqr", this);
    end
  endfunction
  virtual function void connect_phase(uvm_phase phase);
    if (drv != null) drv.seq_item_port.connect(sqr.seq_item_export);
  endfunction
endclass
