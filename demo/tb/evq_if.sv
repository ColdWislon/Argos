// Reset and clock belong to the test bench top; the reset is driven by the tests.
interface evq_rst_if (input logic clk);
  logic rst_n = 1'b0;
endinterface

interface apb_if (input logic clk, input logic rst_n);
  logic        psel = 0, penable = 0, pwrite = 0;
  logic [7:0]  paddr = 0;
  logic [31:0] pwdata = 0;
  logic [3:0]  pstrb = 0;
  logic [31:0] prdata;
  logic        pready, pslverr, irq;
endinterface

interface str_if (input logic clk, input logic rst_n);
  logic        valid = 0;
  logic [15:0] data = 0;
  logic        ready;
endinterface
