module evq_tb;
  import uvm_pkg::*;
  import evq_tb_pkg::*;
  logic clk = 0;
  always #5 clk = ~clk;
  evq_rst_if rst (clk);
  apb_if     apb (clk, rst.rst_n);
  str_if     str (clk, rst.rst_n);
  evq_top dut (.clk, .rst_n(rst.rst_n), .psel(apb.psel), .penable(apb.penable), .pwrite(apb.pwrite), .paddr(apb.paddr),
               .pwdata(apb.pwdata), .pstrb(apb.pstrb), .prdata(apb.prdata), .pready(apb.pready), .pslverr(apb.pslverr),
               .irq(apb.irq), .in_valid(str.valid), .in_ready(str.ready), .in_data(str.data));
  initial begin
    uvm_config_db#(virtual evq_rst_if)::set(null, "*", "rst", rst);
    uvm_config_db#(virtual apb_if)::set(null, "*.apb*", "vif", apb);
    uvm_config_db#(virtual str_if)::set(null, "*.str*", "vif", str);
    uvm_config_db#(virtual apb_if)::set(null, "*.mon", "apb", apb);
    uvm_config_db#(virtual str_if)::set(null, "*.mon", "str", str);
    run_test();
  end
endmodule
