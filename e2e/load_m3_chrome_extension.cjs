// Prepare only the dedicated validation profile on the installed Chrome Stable.
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const [profileArg, extensionArg] = process.argv.slice(2);
if (!profileArg || !extensionArg) throw new Error("usage: node load_m3_chrome_extension.cjs PROFILE EXTENSION");
const profile = fs.realpathSync(profileArg);
const extension = fs.realpathSync(extensionArg);
if (!fs.existsSync(path.join(path.dirname(profile), ".memex-validation"))
    || fs.lstatSync(path.join(profile, "SingletonLock"), { throwIfNoEntry: false })
    || !fs.existsSync(path.join(profile, "NativeMessagingHosts", "dev.memexinbrowser.relay.json"))) {
  throw new Error("Expected a closed, registered Chrome QA profile");
}

const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  `--user-data-dir=${profile}`, "--no-default-browser-check", "--no-first-run",
  "--disable-background-networking", "--no-startup-window",
  "--remote-debugging-pipe", "--enable-unsafe-extension-debugging",
], { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });

const replies = new Map();
let nextId = 0;
let content = "";

chrome.stdio[4].setEncoding("utf8").on("data", chunk => {
  const lines = (content + chunk).split("\0");
  content = lines.pop();
  for (const line of lines) {
    const message = JSON.parse(line);
    const reply = replies.get(message.id);
    if (reply) {
      replies.delete(message.id);
      clearTimeout(reply.timeout);
      if (message.error) reply.reject(new Error(message.error.message));
      else reply.resolve(message.result);
    }
  }
});

function call(method, params = {}) {
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error(`${method} timed out`)), 15_000);
    replies.set(id, { resolve, reject, timeout });
    chrome.stdio[3].write(JSON.stringify({ id, method, params }) + "\0");
  });
}

(async () => {
  const version = await call("Browser.getVersion");
  const installed = await call("Extensions.loadUnpacked", { path: extension });
  console.log(JSON.stringify({ chrome: version.product, extension_id: installed.id }));
  await call("Browser.close");
})().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
  chrome.kill("SIGTERM");
});

chrome.once("exit", () => {
  for (const reply of replies.values()) clearTimeout(reply.timeout);
});
