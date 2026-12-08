#!/usr/bin/env node
// Publish the fork release at HEAD to npm as @drungrin/gsd-path (fork-only).
//
//   node scripts/dev/publish_fork.mjs [--dry-run] [-- <extra npm publish args>]
//
// npm accepts only SemVer, so release X.Y.Z.N is published as X.Y.Z-fork.N
// under the `latest` dist-tag, and the published package.json keeps X.Y.Z.N
// in gsdPathVersion. The installer, the runtime store, and the update check
// read gsdPathVersion, so an npm install stamps the same X.Y.Z.N as a source
// checkout install. The repository's package.json is never modified: the
// script packs HEAD, rewrites the staged copy, smoke-installs it, then
// publishes that copy.
//
// Without --dry-run it refuses unless the tree is clean and HEAD is the
// `chore(fork): release X.Y.Z.N` commit for package.json's version.
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const PACKAGE_NAME = "@drungrin/gsd-path";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const FORK_VERSION = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/;
const NPM = process.platform === "win32" ? "npm.cmd" : "npm";

export function npmVersion(version) {
  const match = FORK_VERSION.exec(version);
  if (!match) throw new Error(`not a fork version X.Y.Z.N: ${version}`);
  const [, major, minor, patch, revision] = match;
  return `${major}.${minor}.${patch}-fork.${revision}`;
}

// The published manifest: SemVer in version, the fork release in
// gsdPathVersion, and no development scripts or dependencies.
export function publishedManifest(manifest) {
  if (manifest.name !== PACKAGE_NAME) {
    throw new Error(`package name must be ${PACKAGE_NAME}, found ${manifest.name}`);
  }
  const published = { ...manifest, version: npmVersion(manifest.version), gsdPathVersion: manifest.version };
  delete published.scripts;
  delete published.devDependencies;
  return published;
}

function git(...args) {
  return execFileSync("git", args, { cwd: ROOT, encoding: "utf8" }).trim();
}

function releaseProblems(version) {
  const problems = [];
  if (git("status", "--porcelain")) problems.push("working tree is not clean");
  const subject = git("log", "-1", "--format=%s");
  if (subject !== `chore(fork): release ${version}`) {
    problems.push(`HEAD is not the release commit for ${version}: ${subject}`);
  }
  return problems;
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { stdio: "inherit", shell: process.platform === "win32", ...options });
  if (result.status !== 0) throw new Error(`${command} ${args.join(" ")} failed (${result.status ?? result.signal})`);
}

// Install the staged package's skills into a scratch Claude root and require
// the stamped VERSION to be the fork release, as an npx install would.
function smokeInstall(packageDir, version) {
  const skillsRoot = fs.mkdtempSync(path.join(os.tmpdir(), "gsd-path-publish-skills-"));
  try {
    run(process.execPath, [path.join(packageDir, "scripts", "install.mjs"), "--claude", "--claude-root", skillsRoot],
      { stdio: ["ignore", "ignore", "inherit"] });
    const stamped = fs.readFileSync(path.join(skillsRoot, "gsd-path", "VERSION"), "utf8").trim();
    if (stamped !== version) throw new Error(`smoke install stamped ${stamped}, expected ${version}`);
  } finally {
    fs.rmSync(skillsRoot, { recursive: true, force: true });
  }
}

function main(argv) {
  const separator = argv.indexOf("--");
  const own = separator === -1 ? argv : argv.slice(0, separator);
  const extra = separator === -1 ? [] : argv.slice(separator + 1);
  const unknown = own.filter((arg) => arg !== "--dry-run");
  if (unknown.length) throw new Error(`unknown option: ${unknown.join(" ")}`);
  const dryRun = own.includes("--dry-run");

  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8"));
  const published = publishedManifest(manifest);
  const problems = releaseProblems(manifest.version);
  if (problems.length && !dryRun) throw new Error(`refusing to publish: ${problems.join("; ")}`);
  for (const problem of problems) console.error(`warning (dry run): ${problem}`);

  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "gsd-path-publish-"));
  try {
    const packed = JSON.parse(execFileSync(NPM, ["pack", "--ignore-scripts", "--json", "--pack-destination", scratch],
      { cwd: ROOT, encoding: "utf8", shell: process.platform === "win32" }));
    execFileSync("tar", ["-xzf", packed[0].filename], { cwd: scratch });
    const packageDir = path.join(scratch, "package");
    fs.writeFileSync(path.join(packageDir, "package.json"), `${JSON.stringify(published, null, 2)}\n`);
    smokeInstall(packageDir, manifest.version);
    run(NPM, ["publish", packageDir, "--access", "public", "--tag", "latest", ...(dryRun ? ["--dry-run"] : []), ...extra],
      { cwd: scratch });
    console.log(`${dryRun ? "dry run: " : ""}published ${PACKAGE_NAME}@${published.version} (fork release ${manifest.version})`);
  } finally {
    fs.rmSync(scratch, { recursive: true, force: true });
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main(process.argv.slice(2));
  } catch (error) {
    console.error(`error: ${error.message}`);
    process.exit(1);
  }
}
