// Support for injected faults. Compiled before the design, simulation only.
//   +ARGOS_FAULT=<n>       switches fault n on (0 or absent: the design is unchanged)
//   +ARGOS_TRACE=<file>    writes every change of the design's pins, one line per change
//   +ARGOS_MOVES           says at the end how often each pin changed, changes that last no time included
package argos_mut_pkg;

  class recorder;
    bit              known[int];                       // faults already reported as exercised
    int              fd;
    longint unsigned sig;                              // signature of everything the outputs did

    function new();
      string f;
      if ($value$plusargs("ARGOS_TRACE=%s", f)) fd = $fopen(f, "w");
    endfunction

    function void exercised(int k);
      if (!known.exists(k)) begin
        known[k] = 1;
        $display("ARGOS_SEEN %0d", k);
      end
    endfunction

    // The sum makes the signature independent of the order in which the pins are sampled.
    function void pin(int idx, bit is_out, longint unsigned cycle, logic [1023:0] v, int w);
      longint unsigned h, part;
      if (is_out) begin
        h = 64'h9E3779B97F4A7C15 * (cycle + 1) + 64'(idx);
        for (int i = 0; i * 64 < w; i++) begin
          part = v[i*64 +: 64];
          if ($isunknown(v[i*64 +: 64])) part ^= 64'hA5A5_5A5A_0F0F_F0F0;
          h = (h ^ part) * 64'hBF58476D1CE4E5B9;
          h = h ^ (h >> 31);
        end
        sig += h;
      end
      if (fd != 0) $fdisplay(fd, "%0d %0d %0h", cycle, idx, v);
    endfunction
  endclass

  recorder rec = new();

  function automatic int active();
    int v;
    if (!$value$plusargs("ARGOS_FAULT=%d", v)) v = 0;
    return v;
  endfunction
  int id = active();

  // Screening build: notes that a fault would have changed a value here, and changes nothing.
  function automatic bit seen(int k, bit differs);
    if (differs) rec.exercised(k);
    return 1'b0;
  endfunction
endpackage

// Bound to the top of the design, one per port. The design itself is not modified.
module argos_pin #(parameter int IDX = 0, parameter int W = 1, parameter bit OUT = 0)
                  (input logic clk, input logic [W-1:0] v);
  logic [W-1:0]    last;
  longint unsigned cycle, moves;
  bit              started;
  always @(v) if ($time > 0) moves++;
  final if ($test$plusargs("ARGOS_MOVES")) $display("ARGOS_MOVES %0d %0d", IDX, moves);
  always @(posedge clk) begin
    cycle   <= cycle + 1;
    started <= 1'b1;
    if (!started || v !== last) begin
      last <= v;
      argos_mut_pkg::rec.pin(IDX, OUT, cycle, 1024'(v), W);
    end
  end
endmodule

module argos_pin_end;
  initial $display("ARGOS_DUT %m");
  final $display("ARGOS_PINS %h", argos_mut_pkg::rec.sig);
endmodule
