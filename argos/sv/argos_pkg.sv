// Evidence recorded by the UVM environment: which requirement was verified, how many times, right after which
// crossing of events and in which configuration. The Python side reads the file; nobody types a number.
//
// In the environment:
//   argos::tick()                              once per clock cycle, from one monitor
//   argos::ev("push", $sformatf("%h", d))      an event seen at the pins, never announced by a driver
//   argos::state("fill", "full")               a state the events must be crossed with
//   argos::state("mode", "drop", 1)            the same for a configuration value
//   argos::finish()                            once, in the report_phase of the base test
//
// Two ways to verify a requirement:
//   `argos_check("REQ-009", "CHK_NO_WAIT", t.pready, "unexpected wait state")
//        the requirement is visible at the pins now
//   argos::fired("REQ-027", "level");  ...  `argos_observe("level", "REQ-016", "CHK_STATUS", got == exp, "...")
//        the model applied the rule REQ-027 to "level" some time ago; the pins show "level" now. The rule counts as
//        verified only here, and it is credited with the crossings and the configuration of the time it was applied.
`include "uvm_macros.svh"

package argos_pkg;
  import uvm_pkg::*;

  typedef longint unsigned u64;

  class waiting_rule;
    int req, cfg;
    u64 first, latest;                          // cycles in which the rule was applied
  endclass

  class argos;
    static const int WINDOW = 16;               // cycles: a crossing further apart than this is not one

    // names are turned into numbers once, everything else works on numbers
    static int    num[string];
    static string nam[$];

    static u64 now;
    static u64 last[int], prev[int];            // event -> latest cycle, and latest cycle before the current one
    static bit has_prev[int];
    static int events[$];                       // events seen so far

    static int cells[int];                      // crossing -> count
    static int with_state[string];              // "crossing or event@state=value" -> count
    static int moves[string];                   // "state:from>to" -> count

    static int cur[int], old[int];              // state -> current value, value before this cycle
    static u64 changed[int];
    static int states[$];
    static bit is_cfg[int];
    static int cfg = -1;

    static int tries[string], fails[string];    // "REQ|CHK"
    static int log_cell[$];                     // crossings in the order they happened
    static u64 log_at[$];
    static int read_to[int];                    // requirement -> position reached in the log
    static int req_cell[u64], req_cfg[u64];

    static waiting_rule waiting[int][$];        // what the model changed -> rules applied and not observed yet
    static int applied[string];                 // requirement -> times its rule was applied

    static int  trace;                          // file for the list of events
    static bit  opened, done, triples;
    static int simultaneous[$];

    static function int id(string s);
      if (!num.exists(s)) begin
        num[s] = nam.size();
        nam.push_back(s);
      end
      return num[s];
    endfunction

    static function void tick();
      now++;
      simultaneous.delete();
      if (now == 1 && $test$plusargs("ARGOS_FIRST_ERROR")) stop_at_first_error();
    endfunction

    // For the runs with an injected fault: the first error is the verdict, the rest of the run would teach nothing.
    // The standard option +UVM_MAX_QUIT_COUNT does the same, but UVM does not see it when it is compiled without DPI.
    static function void stop_at_first_error();
      uvm_report_server server = uvm_report_server::get_server();
      server.set_max_quit_count(1, 0);
    endfunction

    static function void open();
      string f;
      opened = 1;
      triples = $test$plusargs("ARGOS_TRIPLES");
      if ($value$plusargs("ARGOS_EVENTS=%s", f)) trace = $fopen(f, "w");
    endfunction

    static function string span(u64 d);
      if (d <= 2) return $sformatf("%0d", d);
      if (d <= 5) return "3-5";
      return "6-16";
    endfunction

    static function void crossing(string c, bit tight);
      int k = id(c);
      cells[k]++;
      log_cell.push_back(k);
      log_at.push_back(now);
      if (tight) foreach (states[i]) in_state(c, states[i]);
    endfunction

    static function void in_state(string what, int s);
      int v = (changed[s] == now) ? old[s] : cur[s];     // the value at the start of the cycle
      string k = {what, "@", nam[s], "=", nam[v]};
      with_state[k]++;
    endfunction

    static function string triple(string a, string b, string c);
      string tmp;
      if (a > b) begin tmp = a; a = b; b = tmp; end
      if (b > c) begin tmp = b; b = c; c = tmp; end
      if (a > b) begin tmp = a; a = b; b = tmp; end
      return {a, "=", b, "=", c};
    endfunction

    static function void ev(string name, string detail = "");
      int e = id(name);
      if (!opened) open();
      if (trace != 0) $fdisplay(trace, "%0d %s %s", now, name, detail);
      if (!last.exists(e)) events.push_back(e);
      else if (last[e] == now) return;                    // once per cycle
      else begin
        prev[e]     = last[e];
        has_prev[e] = 1;
      end
      last[e] = now;
      // Only a third distinct observation in this cycle can prove a triple.
      if (triples) begin
        foreach (simultaneous[i])
          for (int j = 0; j < i; j++)
            crossing(triple(nam[simultaneous[j]], nam[simultaneous[i]], name), 1);
        simultaneous.push_back(e);
      end
      foreach (events[i]) begin
        int a = events[i];
        u64 p;
        if (a != e && last[a] == now)
          crossing((nam[a] < name) ? {nam[a], "=", name} : {name, "=", nam[a]}, 1);
        if (last[a] == now) begin
          if (!has_prev.exists(a)) continue;
          p = prev[a];
        end else p = last[a];
        if (now - p <= WINDOW) crossing({nam[a], ">", name, ":", span(now - p)}, now - p <= 2);
      end
      foreach (states[i]) in_state(name, states[i]);
    endfunction

    static function void state(string name, string value, bit config_value = 0);
      int s = id(name), v = id(value);
      if (!cur.exists(s)) begin
        states.push_back(s);
        is_cfg[s]  = config_value;
        cur[s]     = v;
        old[s]     = v;
        changed[s] = 0;
        cfg        = -1;
      end else if (cur[s] != v) begin
        string k = {name, ":", nam[cur[s]], ">", value};
        moves[k]++;
        if (changed[s] != now) old[s] = cur[s];
        cur[s]     = v;
        changed[s] = now;
        if (config_value) cfg = -1;
      end
    endfunction

    static function int configuration();
      string t = "";
      if (cfg >= 0) return cfg;
      foreach (states[i]) if (is_cfg[states[i]]) t = {t, (t == "") ? "" : ",", nam[states[i]], "=", nam[cur[states[i]]]};
      cfg = id((t == "") ? "-" : t);
      return cfg;
    endfunction

    static function void credit(int r, string chk, bit ok, int in_cfg, u64 first, u64 latest);
      int from;
      u64 k;
      string key = {nam[r], "|", chk};
      tries[key]++;
      if (!ok) fails[key]++;
      k = {32'(r), 32'(in_cfg)};
      req_cfg[k]++;
      // the crossings of the WINDOW cycles before the rule was applied, each counted once per requirement
      from = read_to.exists(r) ? read_to[r] : 0;
      for (int i = log_cell.size() - 1; i >= from; i--) begin
        if (log_at[i] + WINDOW < first) break;
        if (log_at[i] > latest) continue;
        k = {32'(r), 32'(log_cell[i])};
        req_cell[k]++;
      end
      while (from < log_cell.size() && log_at[from] <= latest) from++;
      read_to[r] = from;
    endfunction

    static function bit check(string req, string chk, bit ok);
      credit(id(req), chk, ok, configuration(), now, now);
      return ok;
    endfunction

    static function void fired(string req, string what);
      int r = id(req), w = id(what);
      waiting_rule n;
      applied[req]++;
      if (waiting.exists(w))
        foreach (waiting[w][i]) if (waiting[w][i].req == r && now - waiting[w][i].latest <= WINDOW) begin
          waiting[w][i].latest = now;
          waiting[w][i].cfg    = configuration();
          return;
        end
      n = new();
      n.req = r; n.first = now; n.latest = now; n.cfg = configuration();
      waiting[w].push_back(n);
    endfunction

    // Returns ok. blame is the rule applied last, the first suspect if the values differ. history says in which cycle
    // each rule was applied since the last check, the latest first: that is where to look.
    static function bit observe(string what, string owner, string chk, bit ok, output string blame, output string history);
      int w = id(what);
      waiting_rule l[$];
      blame   = owner;
      history = "";
      if (waiting.exists(w)) begin
        l = waiting[w];
        waiting.delete(w);
        l.rsort with (item.latest);
        blame = nam[l[0].req];
        if (!ok) foreach (l[i])
          history = {history, (i == 0) ? "; rules applied before it: " : ", ", $sformatf("%s in cycle %0d", nam[l[i].req], l[i].latest)};
        foreach (l[i]) credit(l[i].req, chk, ok || i != 0, l[i].cfg, l[i].first, l[i].latest);
      end
      if (blame == owner || ok) credit(id(owner), chk, ok, configuration(), now, now);
      return ok;
    endfunction

    static function string at();
      return $sformatf(" (cycle %0d)", now);
    endfunction

    // After a reset nothing is left to observe.
    static function void forget();
      waiting.delete();
    endfunction

    static function int hits(string c);
      if (!num.exists(c) || !cells.exists(num[c])) return 0;
      return cells[num[c]];
    endfunction

    static function void finish();
      string f;
      int fd;
      if (done) return;
      done = 1;
      if (!$value$plusargs("ARGOS_EVIDENCE=%s", f)) f = "evidence.txt";
      fd = $fopen(f, "w");
      foreach (tries[k])      $fdisplay(fd, "C %s|%0d|%0d", k, tries[k], fails.exists(k) ? fails[k] : 0);
      foreach (cells[k])      $fdisplay(fd, "X %s|%0d", nam[k], cells[k]);
      foreach (with_state[k]) $fdisplay(fd, "S %s|%0d", k, with_state[k]);
      foreach (moves[k])      $fdisplay(fd, "T %s|%0d", k, moves[k]);
      foreach (req_cell[k])   $fdisplay(fd, "R %s|%s|%0d", nam[k[63:32]], nam[k[31:0]], req_cell[k]);
      foreach (req_cfg[k])    $fdisplay(fd, "G %s|%s|%0d", nam[k[63:32]], nam[k[31:0]], req_cfg[k]);
      foreach (applied[k])    $fdisplay(fd, "A %s|%0d", k, applied[k]);
      $fdisplay(fd, "N %0d", now);
      $fdisplay(fd, "END");                               // without this line the run proves nothing
      $fclose(fd);
      if (trace != 0) $fclose(trace);
    endfunction
  endclass

  // ------------------------------------------------------------------ crossing events in time

  // One thing the environment can do to the design. "causes" is the event it produces at the pins, its own name by
  // default. Several operations may cause the same event in different ways.
  virtual class argos_op extends uvm_object;
    string causes;
    function new(string name = "op", string causes = "");
      super.new(name);
      this.causes = (causes == "") ? name : causes;
    endfunction
    // Makes the operation possible (a queue that is not empty before a read). Called before the timing matters.
    virtual task prepare();
    endtask
    pure virtual task run();
  endclass

  // Runs pairs (and triples) of operations with a controlled offset, from a chosen starting state.
  // It aims first at the crossings listed in +ARGOS_WANT=<file>, and moves the offset until the pins show them.
  virtual class argos_crosser extends uvm_object;
    argos_op ops[string];                       // operations to cross
    string   ways[string][$];                   // event -> operations that cause it
    argos_op starts[string];                    // operations that bring the design to a starting state
    string   names[$], from[$];
    string   want[$];
    int      learnt[string];                    // crossing -> offset that produced it, and the two operations
    string   learnt_a[string], learnt_b[string];
    int      reach = 10;                        // offsets tried: -reach .. +reach
    int      budget;                            // attempts left in this run, so that it ends on a broken design too
    int      missed;

    function new(string name = "crosser");
      super.new(name);
    endfunction

    pure virtual task clocks(int n);            // wait n clock cycles

    function void add(argos_op o);
      ops[o.get_name()] = o;
      ways[o.causes].push_back(o.get_name());
    endfunction

    function void add_start(argos_op o);
      starts[o.get_name()] = o;
    endfunction

    task pair(string a, string b, int offset, string c = "", int offset_c = 0);
      int lead = 0;
      if (offset < lead) lead = offset;
      if (c != "" && offset_c < lead) lead = offset_c;
      ops[a].prepare();
      if (b != a) ops[b].prepare();
      if (c != "" && c != a && c != b) ops[c].prepare();
      fork
        begin
          clocks(-lead);
          ops[a].run();
        end
        begin
          clocks(offset - lead);
          ops[b].run();
        end
        if (c != "") begin
          clocks(offset_c - lead);
          ops[c].run();
        end
      join
      clocks($urandom_range(0, 6));
    endtask

    task start();
      string s;
      if (from.size() == 0) return;
      s = from[$urandom_range(from.size() - 1)];
      starts[s].run();
    endtask

    // "a>b:2" or "a=b"
    static function bit split(string c, output string a, output string b, output int d);
      int p = -1, q = -1;
      for (int i = 0; i < c.len(); i++) begin
        if (c[i] == ">" || c[i] == "=") p = i;
        if (c[i] == ":") q = i;
      end
      if (p < 0) return 0;
      a = c.substr(0, p - 1);
      b = (q < 0) ? c.substr(p + 1, c.len() - 1) : c.substr(p + 1, q - 1);
      d = 0;
      if (q > 0) begin
        string t = c.substr(q + 1, q + 1);
        d = t.atoi();
      end
      return 1;
    endfunction

    // Sweep both offsets, nearest first. Stop at the same per-run budget as pairs.
    task aim_three(string target, string a, string b, string c);
      int n = argos::hits(target);
      if (!ways.exists(a) || !ways.exists(b) || !ways.exists(c)) begin
        `uvm_info("ARGOS_NO_OP", !ways.exists(a) ? a : (!ways.exists(b) ? b : c), UVM_LOW)
        return;
      end
      for (int radius = 0; radius <= reach; radius++)
        for (int x = -radius; x <= radius; x++)
          for (int y = -radius; y <= radius; y++) begin
            if (x != radius && x != -radius && y != radius && y != -radius) continue;
            foreach (ways[a][i]) foreach (ways[b][j]) foreach (ways[c][k]) begin
              if (budget <= 0) return;
              budget--;
              start();
              pair(ways[a][i], ways[b][j], x, ways[c][k], y);
              if (argos::hits(target) > n) return;
            end
          end
      missed++;
      `uvm_info("ARGOS_UNREACHED", target, UVM_LOW)
    endtask

    // Search the offset that produces a crossing. The pins decide, not the drivers.
    task aim(string c);
      string a, b;
      int d, n, off;
      if (!split(c, a, b, d)) return;
      // split uses the last delimiter, so a may itself contain a pair.
      for (int i = 0; i < a.len(); i++) if (a[i] == "=") begin
        aim_three(c, a.substr(0, i-1), a.substr(i+1, a.len()-1), b);
        return;
      end
      if (!ways.exists(a) || !ways.exists(b)) begin
        `uvm_info("ARGOS_NO_OP", ways.exists(a) ? b : a, UVM_LOW)
        return;
      end
      n = argos::hits(c);
      if (learnt.exists(c)) repeat (3) begin
        start();
        pair(learnt_a[c], learnt_b[c], learnt[c]);
        if (argos::hits(c) > n) return;
      end
      foreach (ways[a][i]) foreach (ways[b][j]) for (int k = 0; k <= 2 * reach && budget > 0; k++) begin
        off = d + ((k % 2) ? (k + 1) / 2 : -k / 2);
        budget--;
        start();
        pair(ways[a][i], ways[b][j], off);
        if (argos::hits(c) > n) begin
          learnt[c]   = off;
          learnt_a[c] = ways[a][i];
          learnt_b[c] = ways[b][j];
          return;
        end
      end
      if (budget == 0) return;
      missed++;
      `uvm_info("ARGOS_UNREACHED", c, UVM_LOW)
    endtask

    function void read_want();
      string f, l;
      int fd;
      if (!$value$plusargs("ARGOS_WANT=%s", f)) return;
      fd = $fopen(f, "r");
      if (fd == 0) return;
      while (!$feof(fd)) if ($fscanf(fd, "%s\n", l) == 1) want.push_back(l);
      $fclose(fd);
    endfunction

    // Each seed keeps a random part of the operations: some behaviours only show when others are absent.
    function void pick(bit all);
      names.delete();
      from.delete();
      foreach (ops[n])    if (all || $urandom_range(99) < 65) names.push_back(n);
      foreach (starts[n]) from.push_back(n);
      if (names.size() < 2) begin
        names.delete();
        foreach (ops[n]) names.push_back(n);
      end
    endfunction

    task go(int rounds);
      read_want();
      pick(want.size() != 0);
      want.shuffle();
      budget = 10 * rounds;
      foreach (want[i]) if (i < rounds && budget > 0) aim(want[i]);
      for (int i = want.size(); i < rounds; i++) begin
        string a = names[$urandom_range(names.size() - 1)];
        string b = names[$urandom_range(names.size() - 1)];
        string c = ($urandom_range(3) == 0) ? names[$urandom_range(names.size() - 1)] : "";
        if ($urandom_range(3) != 0) start();              // sometimes carry on from where the last one ended
        pair(a, b, int'($urandom_range(12)) - 4, c, int'($urandom_range(12)) - 4);
      end
    endtask
  endclass
endpackage

`define argos_check(REQ, CHK, OK, MSG) \
  begin \
    if (!argos_pkg::argos::check(REQ, CHK, (OK))) `uvm_error(CHK, {"[", REQ, "] ", MSG, argos_pkg::argos::at()}) \
  end

`define argos_observe(WHAT, OWNER, CHK, OK, MSG) \
  begin \
    string argos_blame, argos_history; \
    if (!argos_pkg::argos::observe(WHAT, OWNER, CHK, (OK), argos_blame, argos_history)) \
      `uvm_error(CHK, {"[", argos_blame, "] ", MSG, argos_pkg::argos::at(), argos_history}) \
  end

// A property on the pins: WHEN is a boolean expression, THEN the rest of the property.
`define argos_property(REQ, CHK, CLK, RST_N, WHEN, THEN) \
  CHK: assert property (@(posedge CLK) disable iff (!(RST_N)) (WHEN) |-> THEN) \
    else begin \
      void'(argos_pkg::argos::check(REQ, `"CHK`", 0)); \
      uvm_pkg::uvm_report_error(`"CHK`", {"[", REQ, "] property failed"}, uvm_pkg::UVM_NONE, `__FILE__, `__LINE__); \
    end \
  always @(posedge CLK) if ((RST_N) && (WHEN)) void'(argos_pkg::argos::check(REQ, `"CHK`", 1));
