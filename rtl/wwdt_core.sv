module wwdt_core (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        pause,
  input  logic        kick_hw,
  input  logic        en,
  input  logic        winen,
  input  logic        hwken,
  input  logic [1:0]  presc,
  input  logic [15:0] timeout,
  input  logic [15:0] window,
  input  logic [15:0] warn,
  input  logic        start,
  input  logic        presc_change,
  input  logic        key_wr,
  input  logic [15:0] key,
  output logic [15:0] count,
  output logic [3:0]  bites,
  output logic        ev_warn,
  output logic        ev_early,
  output logic        ev_badkey,
  output logic        ev_expired,
  output logic        rst_req
);
  localparam logic [15:0] KEY1 = 16'h5A5A, KEY2 = 16'hA5A5;
  localparam logic [4:0]  KEY_LIMIT = 5'd16;
  localparam logic [2:0]  RST_CYCLES = 3'd4;

  logic       armed;
  logic [4:0] age;
  logic       key_en, kick_sw, request, accept;
  logic [2:0] div, div_max;
  logic       tick;
  logic [2:0] rst_cnt;

  // key sequence
  assign key_en    = key_wr && en;
  assign kick_sw   = key_en && key == KEY2 && armed;
  assign ev_badkey = key_en && key != KEY1 && !kick_sw;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      armed <= 1'b0;
      age   <= '0;
    end else if (key_en) begin
      armed <= key == KEY1;
      age   <= '0;
    end else if (armed) begin
      if (age == KEY_LIMIT) armed <= 1'b0;
      else age <= age + 5'd1;
    end
  end

  // kick
  assign request  = en && (kick_sw || (kick_hw && hwken));
  assign ev_early = request && winen && count > window;
  assign accept   = request && !ev_early;

  // prescaler
  always_comb begin
    case (presc)
      2'd0:    div_max = 3'd0;
      2'd1:    div_max = 3'd1;
      2'd2:    div_max = 3'd3;
      default: div_max = 3'd7;
    endcase
  end

  assign tick = en && !pause && div == div_max;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) div <= '0;
    else if (!en || presc_change) div <= '0;
    else if (!pause) div <= (tick || accept) ? '0 : div + 3'd1;
  end

  // counter
  assign ev_expired = tick && count == '0 && !kick_sw;
  assign ev_warn    = tick && !accept && count != '0 && warn != '0 && count - 16'd1 == warn;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) count <= '0;
    else if (start || accept) count <= timeout;
    else if (tick) count <= (count == '0) ? timeout : count - 16'd1;
  end

  // expiry
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bites   <= '0;
      rst_cnt <= '0;
    end else begin
      if (ev_expired) bites <= bites + 4'd1;
      if (rst_cnt != '0) rst_cnt <= rst_cnt - 3'd1;
      else if (ev_expired) rst_cnt <= RST_CYCLES;
    end
  end

  assign rst_req = rst_cnt != '0;
endmodule
