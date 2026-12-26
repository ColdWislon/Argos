module counter(input logic clk, reset, enable, input logic [7:0] data,
               output logic [7:0] lanes[1:0], signals.device bus);
  logic [7:0] count, mirror;
  always_ff @(posedge clk) begin
    if (reset) count <= 0;
    else if (enable && data != 0) count <= count + 1;
    else if (data == 0 && count > 0) count <= count - 1;
    if (reset) mirror <= 0;
    else if (enable) mirror <= data;
    else mirror <= mirror + 1;
  end
  assign lanes[0] = count;
  assign lanes[1] = mirror;
  assign bus.ready = count < 10;
endmodule
