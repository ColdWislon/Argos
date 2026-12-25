// Storage of the event queue: 12 entries, not a power of two.
module evq_fifo #(
  parameter int DEPTH = 12,
  parameter int W     = 16
) (
  input  logic                       clk,
  input  logic                       rst_n,
  input  logic                       flush,
  input  logic                       push,       // an event is accepted this cycle
  input  logic [W-1:0]               push_data,
  input  logic                       pop,        // the oldest entry is read this cycle
  input  logic                       overwrite,  // when full, replace the oldest entry instead of dropping the new one
  output logic [W-1:0]               head,
  output logic [$clog2(DEPTH+1)-1:0] level,
  output logic [$clog2(DEPTH+1)-1:0] level_next,
  output logic                       lost
);
  localparam int PW = $clog2(DEPTH);
  localparam int LW = $clog2(DEPTH+1);

  logic [W-1:0]  mem [DEPTH];
  logic [PW-1:0] wr_ptr, rd_ptr;
  logic          full, empty, do_pop, do_push, evict;

  assign full    = (level == LW'(DEPTH));
  assign empty   = (level == '0);
  assign do_pop  = pop && !empty;
  assign lost    = push && full && !do_pop && !flush;
  assign evict   = lost && overwrite;
  assign do_push = push && (!lost || overwrite);
  assign head    = mem[rd_ptr];

  function automatic logic [PW-1:0] step(input logic [PW-1:0] p);
    return (p == PW'(DEPTH-1)) ? '0 : p + 1'b1;
  endfunction

  always_comb begin
    if (flush)
      level_next = push ? LW'(1) : '0;
    else begin
      level_next = level;
      if (do_push && !evict) level_next = level_next + 1'b1;
      if (do_pop)            level_next = level_next - 1'b1;
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_ptr <= '0;
      rd_ptr <= '0;
      level  <= '0;
    end else begin
      level <= level_next;
      if (do_push) wr_ptr <= step(wr_ptr);
      if (flush)                rd_ptr <= wr_ptr;
      else if (do_pop || evict) rd_ptr <= step(rd_ptr);
    end
  end

  always_ff @(posedge clk) if (do_push) mem[wr_ptr] <= push_data;
endmodule
