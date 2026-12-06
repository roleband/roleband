/* A static file server for a built directory, used by the workbench's
 * Playwright config to serve `storybook-static`.
 *
 * Why not `vite preview`: this project's Vite config serves a preview under the
 * app's own Content-Security-Policy and proxies `/api`, both of which belong to
 * the app and neither of which the workbench should answer. A dozen lines of
 * `node:http` serve the build as it is, with no policy of their own and no
 * dependency to pin.
 *
 * It answers only files that are inside the root, and nothing else: no
 * single-page fallback, so a request for a story that is not in the build is a
 * 404 a test can see rather than an index page that renders nothing.
 */
import { createReadStream } from "node:fs";
import { realpath, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { join, resolve, sep } from "node:path";

const TYPES = {
  html: "text/html; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  mjs: "text/javascript; charset=utf-8",
  css: "text/css; charset=utf-8",
  json: "application/json; charset=utf-8",
  map: "application/json; charset=utf-8",
  txt: "text/plain; charset=utf-8",
  svg: "image/svg+xml",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  gif: "image/gif",
  ico: "image/x-icon",
  webp: "image/webp",
  woff: "font/woff",
  woff2: "font/woff2",
  ttf: "font/ttf",
};

function argument(name, fallback) {
  const at = process.argv.indexOf(`--${name}`);
  if (at < 0) return fallback;
  const value = process.argv[at + 1];
  if (!value || value.startsWith("--")) throw new Error(`--${name} needs a value`);
  return value;
}

/* Resolved through its own links, so the boundary below compares a real path
   with a real path. */
const root = await realpath(resolve(argument("root", "storybook-static")));
const port = Number(argument("port", "6007"));
if (!Number.isSafeInteger(port) || port < 1 || port > 65535) throw new Error("--port must be a port number");

/** The file a request names, or null when its text points outside the root: a
 *  `..` segment survives `decodeURIComponent`, so the resolved path is what
 *  decides, not the text of the request.
 *
 *  This reads no disk and so cannot see a link: a name that resolves inside
 *  the root may still BE a link to somewhere else, which `inside` settles
 *  before anything is served. */
function fileFor(url) {
  let path;
  try {
    path = decodeURIComponent(new URL(url, "http://127.0.0.1").pathname);
  } catch {
    return null;
  }
  const file = resolve(join(root, `.${path}`));
  if (file !== root && !file.startsWith(root + sep)) return null;
  return path.endsWith("/") ? join(file, "index.html") : file;
}

/** Whether a path that exists is the root or under it, with every link
 *  followed. A link inside the root may name any file the user can read, so
 *  the lexical check above is not the one that decides. Throws when the path
 *  does not exist, which the caller answers as a 404. */
async function inside(path) {
  const real = await realpath(path);
  return real === root || real.startsWith(root + sep) ? real : null;
}

const server = createServer(async (request, response) => {
  const file = request.url ? fileFor(request.url) : null;
  if (!file) {
    response.writeHead(403).end("outside the root");
    return;
  }
  let target = file;
  try {
    if ((await stat(file)).isDirectory()) target = join(file, "index.html");
    const real = await inside(target);
    if (!real) {
      response.writeHead(403).end("outside the root");
      return;
    }
    target = real;
  } catch {
    response.writeHead(404).end("not found");
    return;
  }
  const extension = target.split(".").pop()?.toLowerCase() ?? "";
  response.writeHead(200, {
    "content-type": TYPES[extension] ?? "application/octet-stream",
    // A served build is read once per run; a cached answer only hides a rebuild.
    "cache-control": "no-store",
  });
  // The head is already sent, so a read that fails now can only end the body:
  // left open, it would hold a test until its timeout instead of failing it.
  createReadStream(target).on("error", () => response.destroy()).pipe(response);
});

server.listen(port, "127.0.0.1", () => {
  process.stdout.write(`serving ${root} on http://127.0.0.1:${port}\n`);
});
