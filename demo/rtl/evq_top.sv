module evq_top (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [7:0]  paddr,
  input  logic [31:0] pwdata,
  input  logic [3:0]  pstrb,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        pslverr,
  output logic        irq,
  input  logic        in_valid,
  output logic        in_ready,
  input  logic [15:0] in_data
);
  logic        en, flush, pop, push, lost;
  logic [1:0]  mode;
  logic [15:0] head;
  logic [3:0]  level, level_next;

  localparam logic [1:0] DROP = 2'd1, OVERWRITE = 2'd2;

  assign in_ready = en && (mode == DROP || mode == OVERWRITE || level != 4'd12);
  assign push     = in_valid && in_ready;

  evq_fifo #(.DEPTH(12), .W(16)) u_fifo (
    .clk, .rst_n, .flush, .push, .push_data(in_data), .pop, .overwrite(mode == OVERWRITE),
    .head, .level, .level_next, .lost);

  evq_regs u_regs (
    .clk, .rst_n, .psel, .penable, .pwrite, .paddr, .pwdata, .pstrb, .prdata, .pready, .pslverr, .irq,
    .en, .mode, .flush, .pop, .head, .level, .level_next, .lost);
endmodule
