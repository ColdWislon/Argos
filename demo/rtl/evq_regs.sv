// APB slave, registers, interrupts and ageing timer of the event queue.
module evq_regs (
  input  logic        clk,
  input  logic        rst_n,
  // APB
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
  // queue
  output logic        en,
  output logic [1:0]  mode,
  output logic        flush,
  output logic        pop,
  input  logic [15:0] head,
  input  logic [3:0]  level,
  input  logic [3:0]  level_next,
  input  logic        lost
);
  localparam logic [7:0] A_CTRL = 8'h00, A_WMARK = 8'h04, A_STATUS = 8'h08, A_STAT = 8'h0C,
                         A_IEN  = 8'h10, A_DATA  = 8'h14, A_DROPS  = 8'h18, A_TMO  = 8'h1C;
  localparam logic [3:0] FULL_LEVEL = 4'd12;

  logic [3:0] wmark, stat, ien, set, clr;
  logic [7:0] drops, timeout, timer;
  logic       waited, access, wr, rd, hit, empty, tmo_hit, wmark_wr, tmo_wr;
  logic [3:0] wmark_new;

  assign empty  = (level == 4'd0);
  assign hit    = (paddr[1:0] == 2'b00) && (paddr <= A_TMO);
  assign access = psel && penable && pready;
  assign wr     = access && pwrite && hit;
  assign rd     = access && !pwrite && hit;

  // DATA is read with one wait state
  assign pready  = !(psel && penable && !pwrite && paddr == A_DATA) || waited;
  assign pslverr = access && !hit;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) waited <= 1'b0;
    else        waited <= psel && penable && !pready;

  assign flush = wr && paddr == A_CTRL && pstrb[1] && pwdata[8];
  assign pop   = rd && paddr == A_DATA && !empty;

  always_comb begin
    prdata = '0;
    if (psel && !pwrite && hit) begin
      case (paddr)
        A_CTRL:   prdata = {29'b0, mode, en};
        A_WMARK:  prdata = {28'b0, wmark};
        A_STATUS: prdata = {22'b0, level == FULL_LEVEL, empty, 4'b0, level};
        A_STAT:   prdata = {28'b0, stat};
        A_IEN:    prdata = {28'b0, ien};
        A_DATA:   prdata = empty ? 32'b0 : {1'b1, 15'b0, head};
        A_DROPS:  prdata = {24'b0, drops};
        A_TMO:    prdata = {24'b0, timeout};
        default:  prdata = '0;
      endcase
    end
  end

  // configuration registers
  assign wmark_wr  = wr && paddr == A_WMARK && pstrb[0];
  assign tmo_wr    = wr && paddr == A_TMO && pstrb[0];
  assign wmark_new = pwdata[3:0];
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      en      <= 1'b0;
      mode    <= 2'd0;
      wmark   <= '0;
      ien     <= '0;
      timeout <= '0;
    end else begin
      if (wr && paddr == A_CTRL && pstrb[0]) begin
        en   <= pwdata[0];
        mode <= pwdata[2:1];
      end
      if (wmark_wr)                         wmark   <= wmark_new;
      if (wr && paddr == A_IEN && pstrb[0]) ien     <= pwdata[3:0];
      if (tmo_wr)                           timeout <= pwdata[7:0];
    end
  end

  // ageing timer
  assign tmo_hit = en && !empty && timeout != 8'd0 && (timer + 8'd1 >= timeout);
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n)                                            timer <= '0;
    else if (!en || empty || timeout == 8'd0)              timer <= '0;
    else if (pop || flush || tmo_wr || tmo_hit)            timer <= '0;
    else                                                   timer <= timer + 8'd1;
  end

  // status bits: an event wins over a clear in the same cycle
  assign set[0] = (wmark != 4'd0 && level < wmark && level_next >= wmark) ||
                  (wmark_wr && wmark_new != 4'd0 && level >= wmark_new);
  assign set[1] = lost;
  assign set[2] = rd && paddr == A_DATA && empty;
  assign set[3] = tmo_hit;
  assign clr    = (wr && paddr == A_STAT && pstrb[0]) ? pwdata[3:0] : 4'd0;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      stat <= '0;
      irq  <= 1'b0;
    end else begin
      stat <= (stat & ~clr) | set;
      irq  <= |(stat & ien);
    end
  end

  // lost events: a loss in the cycle of the read is not forgotten
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n)                              drops <= '0;
    else if (rd && paddr == A_DROPS)         drops <= {7'b0, lost};
    else if (lost && drops != 8'hFF)         drops <= drops + 8'd1;
  end
endmodule
