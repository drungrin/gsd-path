import assert from "node:assert/strict";
import test from "node:test";

import { PACKAGE_NAME, npmVersion, publishedManifest } from "../scripts/dev/publish_fork.mjs";

test("fork release maps to a SemVer prerelease of its upstream base", () => {
  assert.equal(npmVersion("1.7.1.90"), "1.7.1-fork.90");
  assert.equal(npmVersion("1.8.0.105"), "1.8.0-fork.105");
  for (const bad of ["1.7.1", "1.7.1-fork.90", "1.7.1.90.1", "v1.7.1.90"]) {
    assert.throws(() => npmVersion(bad), /not a fork version/);
  }
});

test("published manifest keeps the fork release and drops development fields", () => {
  const manifest = {
    name: PACKAGE_NAME, version: "1.7.1.91", bin: { "gsd-path": "scripts/install.mjs" },
    scripts: { prepublishOnly: "npm run verify:release" }, devDependencies: { yaml: "^2" },
  };
  const published = publishedManifest(manifest);
  assert.equal(published.version, "1.7.1-fork.91");
  assert.equal(published.gsdPathVersion, "1.7.1.91");
  assert.deepEqual(published.bin, manifest.bin);
  assert.ok(!("scripts" in published) && !("devDependencies" in published));
  assert.equal(manifest.version, "1.7.1.91");
  assert.throws(() => publishedManifest({ ...manifest, name: "@opengsd/gsd-path" }), /package name must be/);
});
