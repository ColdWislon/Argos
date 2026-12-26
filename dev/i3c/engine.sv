// Small controller sequencer at the decoded transaction interface. No wire PHY.
module engine(input logic clk, reset, inject_collision, inject_parity,
              input logic [7:0] payload, response,
              output logic [3:0] op,
              output logic [6:0] addr, new_addr,
              output logic [47:0] pid,
              output logic [7:0] data,
              output logic t);
  logic [3:0] phase;
  logic [6:0] first, second;
  always_ff @(posedge clk) begin
    if (reset) begin
      phase <= 0;
      first <= 7'h22;
      second <= inject_collision ? 7'h22 : 7'h23;
    end else begin
      phase <= phase + 1;
      if (phase == 4) second <= 7'h32;
    end
  end
  always_comb begin
    op = phase;
    addr = second;
    new_addr = 7'h32;
    pid = 48'h123400000002;
    data = response;
    t = 0;
    case (phase)
      1: begin addr = first; pid = 48'h123400000001; end
      6: addr = first;
      7: begin data = payload; t = (~^payload) ^ inject_parity; end
      default: ;
    endcase
  end
endmodule
