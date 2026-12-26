# Argos

Facts that you cannot guess. For everything else, look in the files.

- `python3 -m argos next` says what to do and which agent does it. `python3 -m argos help` lists the commands.
- For a verification request, choose `lead`. Only lead runs `python3 -m argos auto`. People decide and sign.
- The specification decides what is right. The RTL never does. If the specification is silent: `python3 -m argos question add`.
- Simulations go through argos, which handles the simulator, LSF or this machine, and the verdict. Never call xrun, verilator, imc, jg or bsub yourself.
- `argos_data/` is the memory of the project. Only argos writes in it.
- Any number (runs, coverage, detection, bugs) comes from an argos command. Never from you.
- A test that passes proves nothing on its own. What counts: would it have failed if the design were wrong?
