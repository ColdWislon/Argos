module wwdt_top (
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
  input  logic        kick_hw,
  input  logic        pause,
  output logic        irq,
  output logic        rst_req
);
  logic        en, winen, hwken, start, presc_change, key_wr;
  logic        ev_warn, ev_early, ev_badkey, ev_expired;
  logic [1:0]  presc;
  logic [3:0]  bites;
  logic [15:0] timeout, window, warn, key, count;

  wwdt_regs u_regs (
    .clk, .rst_n, .psel, .penable, .pwrite, .paddr, .pwdata, .pstrb, .prdata, .pready, .pslverr, .irq,
    .en, .winen, .hwken, .presc, .timeout, .window, .warn, .start, .presc_change, .key_wr, .key,
    .count, .bites, .ev_warn, .ev_early, .ev_badkey, .ev_expired);

  wwdt_core u_core (
    .clk, .rst_n, .pause, .kick_hw, .en, .winen, .hwken, .presc, .timeout, .window, .warn, .start, .presc_change,
    .key_wr, .key, .count, .bites, .ev_warn, .ev_early, .ev_badkey, .ev_expired, .rst_req);
endmodule
