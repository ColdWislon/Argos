module bench;
  bit clk, reset, inject_collision, inject_parity;
  logic [7:0] payload, response, data;
  logic [3:0] op;
  logic [6:0] addr, new_addr;
  logic [47:0] pid;
  logic t;
  engine dut(.*);
  string path;
  int trace_fd, evidence_fd, errors;
  initial begin
    inject_collision = $test$plusargs("COLLISION");
    inject_parity = $test$plusargs("BAD_PARITY");
    payload = 8'ha5;
    response = 8'h17;
    if (!$value$plusargs("TRACE=%s", path)) $fatal;
    trace_fd = $fopen(path, "w");
    for (int i = 0; i < 13; i++) begin
      reset = (i == 0);
      #1 clk = 1;
      #1 clk = 0;
      if (op !== i[3:0]) errors++;
      $fwrite(trace_fd, "%0d main ", i);
      case (op)
        0: $fdisplay(trace_fd, "HJ");
        1, 2: $fdisplay(trace_fd, "DAA 0x%h 0x%h", pid, addr);
        3: $fdisplay(trace_fd, "ENEC 0x%h", addr);
        4: $fdisplay(trace_fd, "SETNEWDA 0x%h 0x%h", addr, new_addr);
        5: $fdisplay(trace_fd, "IBI 0x%h", addr);
        6: $fdisplay(trace_fd, "START 0x%h W", addr);
        7, 9: $fdisplay(trace_fd, "DATA 0x%h %0d", data, t);
        8: $fdisplay(trace_fd, "RESTART 0x%h R", addr);
        10: $fdisplay(trace_fd, "STOP");
        11: $fdisplay(trace_fd, "DISEC 0x%h", addr);
        12: $fdisplay(trace_fd, "RSTDAA");
        default: $fdisplay(trace_fd, "UNKNOWN");
      endcase
    end
    $fdisplay(trace_fd, "END");
    $fclose(trace_fd);
    if (!$value$plusargs("ARGOS_EVIDENCE=%s", path)) $fatal;
    evidence_fd = $fopen(path, "w");
    $fdisplay(evidence_fd, "C REQ-001|PHASE|13|%0d", errors);
    $fdisplay(evidence_fd, "N 13");
    $fdisplay(evidence_fd, "END");
    $fclose(evidence_fd);
    $display("UVM_ERROR : %0d", errors);
    $display("UVM_FATAL : 0");
    $finish;
  end
endmodule
