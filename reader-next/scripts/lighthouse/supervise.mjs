// Runs one command and never outlives the script that started it:
//
//   node scripts/lighthouse/supervise.mjs <command> [args…]      with a pipe held open on stdin
//
// The caller starts this detached, so it leads its own process group. When its stdin ends (the caller closed the pipe, or died in any
// way, SIGKILL included) the whole group is killed: the command and whatever it started. Otherwise it exits with the command's code.
import { spawn } from "node:child_process";

const [command, ...args] = process.argv.slice(2);
const child = spawn(command, args, { stdio: ["ignore", "inherit", "inherit"] });
const killGroup = () => {
  try {
    process.kill(-process.pid, "SIGKILL");
  } catch {
    child.kill("SIGKILL"); // not a group leader (started by hand)
    process.exit(1);
  }
};
child.on("error", (e) => {
  console.error(`${command}: ${e.message}`);
  process.exit(127);
});
child.on("exit", (code) => process.exit(code ?? 1));
process.stdin.on("end", killGroup);
process.stdin.on("error", killGroup);
process.stdin.resume();
