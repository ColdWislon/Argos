module wwdt_regs (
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
  output logic        en,
  output logic        winen,
  output logic        hwken,
  output logic [1:0]  presc,
  output logic [15:0] timeout,
  output logic [15:0] window,
  output logic [15:0] warn,
  output logic        start,
  output logic        presc_change,
  output logic        key_wr,
  output logic [15:0] key,
  input  logic [15:0] count,
  input  logic [3:0]  bites,
  input  logic        ev_warn,
  input  logic        ev_early,
  input  logic        ev_badkey,
  input  logic        ev_expired
);
  localparam logic [7:0] A_CTRL = 8'h00, A_TIMEOUT = 8'h04, A_WINDOW = 8'h08, A_WARN = 8'h0C, A_COUNT = 8'h10,
                         A_KICK = 8'h14, A_STAT = 8'h18, A_IRQ_EN = 8'h1C, A_LOCK = 8'h20, A_BITES = 8'h24;

  logic       access, wr, wr_cfg, known, protect, locked;
  logic       st_warn, st_early, st_badkey, st_expired;
  logic [3:0] clr, irq_en, stat;

  assign pready  = 1'b1;
  assign access  = psel && penable && pready;
  assign wr      = access && pwrite;
  assign protect = locked && (paddr == A_CTRL || paddr == A_TIMEOUT || paddr == A_WINDOW || paddr == A_WARN);
  assign wr_cfg  = wr && !protect;
  assign pslverr = access && (!known || (pwrite && protect));

  // read
  always_comb begin
    known  = 1'b1;
    prdata = '0;
    case (paddr)
      A_CTRL:    prdata = {26'b0, presc, 1'b0, hwken, winen, en};
      A_TIMEOUT: prdata = {16'b0, timeout};
      A_WINDOW:  prdata = {16'b0, window};
      A_WARN:    prdata = {16'b0, warn};
      A_COUNT:   prdata = {16'b0, count};
      A_KICK:    prdata = '0;
      A_STAT:    prdata = {28'b0, stat};
      A_IRQ_EN:  prdata = {28'b0, irq_en};
      A_LOCK:    prdata = {31'b0, locked};
      A_BITES:   prdata = {28'b0, bites};
      default:   known  = 1'b0;
    endcase
  end

  // configuration
  assign start        = wr_cfg && paddr == A_CTRL && pstrb[0] && pwdata[0] && !en;
  assign presc_change = wr_cfg && paddr == A_CTRL && pstrb[0] && pwdata[5:4] != presc;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      {presc, hwken, winen, en} <= '0;
      timeout <= 16'h00FF;
      window  <= '0;
      warn    <= '0;
      irq_en  <= '0;
      locked  <= 1'b0;
    end else begin
      if (wr_cfg && paddr == A_CTRL && pstrb[0]) {presc, hwken, winen, en} <= {pwdata[5:4], pwdata[2:0]};
      if (wr_cfg && paddr == A_TIMEOUT) begin
        if (pstrb[0]) timeout[7:0]  <= pwdata[7:0];
        if (pstrb[1]) timeout[15:8] <= pwdata[15:8];
      end
      if (wr_cfg && paddr == A_WINDOW) begin
        if (pstrb[0]) window[7:0]  <= pwdata[7:0];
        if (pstrb[1]) window[15:8] <= pwdata[15:8];
      end
      if (wr && paddr == A_WARN) begin
        if (pstrb[0]) warn[7:0]  <= pwdata[7:0];
        if (pstrb[1]) warn[15:8] <= pwdata[15:8];
      end
      if (wr && paddr == A_IRQ_EN && pstrb[0]) irq_en <= pwdata[3:0];
      if (wr && paddr == A_LOCK && pstrb[0] && pwdata[0]) locked <= 1'b1;
    end
  end

  assign key_wr = wr && paddr == A_KICK && pstrb[1:0] == 2'b11;
  assign key    = pwdata[15:0];

  // status and interrupt
  assign clr  = (wr && paddr == A_STAT && pstrb[0]) ? pwdata[3:0] : 4'b0;
  assign stat = {st_expired, st_badkey, st_early, st_warn};

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st_warn    <= 1'b0;
      st_early   <= 1'b0;
      st_badkey  <= 1'b0;
      st_expired <= 1'b0;
      irq        <= 1'b0;
    end else begin
      if (ev_warn) st_warn <= 1'b1;
      else if (clr[0]) st_warn <= 1'b0;
      if (clr[1]) st_early <= 1'b0;
      else if (ev_early) st_early <= 1'b1;
      if (ev_badkey) st_badkey <= 1'b1;
      else if (clr[2]) st_badkey <= 1'b0;
      if (ev_expired) st_expired <= 1'b1;
      else if (clr[3]) st_expired <= 1'b0;
      irq <= |(stat & irq_en);
    end
  end
endmodule
