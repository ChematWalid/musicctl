// Minimal stand-in for cliamp 3's plugin host, to run the lyrics visualizer offline.
// usage: node harness.mjs <lyrics.wasm> <position> <track> [config as JSON]  -> one 9x80 frame
// The plugin gets no directories, environment or arguments, as in cliamp.
import { existsSync, readFileSync } from "node:fs";
import { WASI } from "node:wasi";

const [wasm, position, track, config = "{}"] = process.argv.slice(2);
const ROWS = 9, COLS = 80;
const services = {
  config: () => JSON.parse(config),
  "track.get": () => ({ path: track }),
  "player.get": () => ({ position: Number(position) }),
  "fs.exists": ({ path }) => existsSync(path),
  "fs.read": ({ path }) => readFileSync(path, "utf8"),
};

let guest, reply;
const memory = (ptr, size) => new Uint8Array(guest.memory.buffer, ptr, size);
const cliamp = {
  call(ptr, size) {
    const { method, params } = JSON.parse(Buffer.from(memory(ptr, size)).toString());
    const service = services[method];
    reply = Buffer.from(JSON.stringify(service ? { result: service(params) } : { error: `no ${method}` }));
    return reply.length;
  },
  read(ptr, size) {
    memory(ptr, size).set(reply);
    return reply.length;
  },
};
const wasi = new WASI({ version: "preview1" });
const { instance } = await WebAssembly.instantiate(readFileSync(wasm), { cliamp, ...wasi.getImportObject() });
guest = instance.exports;
wasi.initialize(instance);

function exchange(name, data) {
  memory(guest.cliamp_alloc(data.length), data.length).set(data);
  const packed = guest[name](data.length);
  return Buffer.from(memory(Number(BigInt.asUintN(64, packed) >> 32n), Number(packed & 0xffffffffn))).toString();
}

const answer = JSON.parse(exchange("cliamp_handle", Buffer.from(JSON.stringify({ method: "app.start", params: {} }))));
if (answer.error) throw new Error(answer.error);
const frame = Buffer.alloc(16 + 10 * 4);
frame.writeUInt32LE(ROWS, 0);
frame.writeUInt32LE(COLS, 4);
process.stdout.write(exchange("cliamp_render", frame) + "\n");
