// Standalone HDL bench. Emit Argos evidence and the summary fields used by its UVM log reader.
module bench;
  signals bus();
  bit clk;
  logic reset, enable;
  logic [7:0] data, lanes[1:0], expected;
  counter dut(.*);
  string path;
  int fd, trace_fd, errors;
  initial begin
    if ($value$plusargs("ARGOS_EVENTS=%s", path)) trace_fd = $fopen(path, "w");
    for (int i = 0; i < 32; i++) begin
      reset = (i == 0);
      enable = (i % 3 != 0);
      data = (i % 5 == 0) ? 0 : i[7:0];
      if (reset) expected = 0;
      else if (enable && data != 0) expected++;
      else if (data == 0 && expected != 0) expected--;
      #1 clk = 1;
      #1 clk = 0;
      if (trace_fd) $fdisplay(trace_fd, "%0d sample %0h", i, data);
      if (lanes[0] !== expected) errors++;
    end
    if (trace_fd) $fclose(trace_fd);
    if ($value$plusargs("ARGOS_EVIDENCE=%s", path)) begin
      fd = $fopen(path, "w");
      $fdisplay(fd, "C REQ-001|COUNT|32|%0d", errors);
      $fdisplay(fd, "N 32");
      $fdisplay(fd, "END");
      $fclose(fd);
    end
    $display("UVM_ERROR : %0d", errors);
    $display("UVM_FATAL : 0");
    $finish;
  end
endmodule
