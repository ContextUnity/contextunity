import assert from "node:assert/strict";
import { chmod, mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { compileWorkflowFile, derivePiReviewReceipts, deriveToolReceipts, PiGovernedWorkflowRuntime } from "@contextunity/pi-governed-workflow";
import contextUnityDevExtension from "../src/index.js";

type Tool = { name: string; execute: (...args: any[]) => Promise<any> };
const workflowPath = fileURLToPath(new URL("../skills/contextunity-governed-development/workflow.yaml", import.meta.url));
const testCwd = fileURLToPath(new URL("..", import.meta.url));
function tools(): Map<string, Tool> { const values = new Map<string, Tool>(); contextUnityDevExtension({ registerTool(tool: Tool) { values.set(tool.name, tool); } } as never); return values; }
type Source = { id: string; tool: string; input?: Record<string, unknown>; details?: unknown; text?: string; isError?: boolean };
function context(state: string, sources: Source[], old: Source[] = []) {
  const entries: any[] = [];
  const append = (source: Source) => {
    entries.push({ type: "message", message: { role: "assistant", content: [{ type: "toolCall", id: source.id, name: source.tool, arguments: source.input ?? {} }] } });
    entries.push({ type: "message", message: { role: "toolResult", toolCallId: source.id, toolName: source.tool, content: [{ type: "text", text: source.text ?? "ok" }], details: source.details ?? {}, isError: source.isError ?? false } });
  };
  old.forEach(append);
  entries.push({ type: "custom", customType: "pi-governed-workflow/state-v1", data: { current: state, revision: 7, run: { id: "run-current" } } });
  sources.forEach(append);
  return { sessionManager: { getBranch: () => entries } };
}
const rows = [{ id: "runtime", treatment: "change", critical: true, ownerPaths: ["services/forge/runtime.py"], invariant: "owner", negativeScenarioIds: ["missing"], plannedProofIds: ["focused"], reviewScopePaths: ["services/forge/tests/test_runtime.py"] }];
async function transitionWithReceipt(toolName: string, details: unknown, current: string, expected: string) {
  const workflow = await compileWorkflowFile(workflowPath);
  const runtime = await PiGovernedWorkflowRuntime.load({ workflowPath, skillRoots: [fileURLToPath(new URL("../skills", import.meta.url))], cwd: testCwd, task: { key: "CU-local" }, facts: { "changed-set": "sha256:test" } });
  runtime.state = { ...runtime.state, current };
  const receipt = deriveToolReceipts({ toolName, details, isError: false, workflow, state: runtime.state })[0];
  assert.ok(receipt); assert.equal(receipt.status, current === "red" ? "expected_failure" : "pass");
  runtime.recordReceipt(receipt);
  if (current === "handoff") {
    const full = runtime.state.receipts[receipt.id]!;
    for (const id of workflow.closure!.requiredReceipts) if (id !== receipt.id) {
      const seeded: any = { ...full, id, owner: workflow.receipts[id]!.owner, status: "pass" }; delete seeded.evidence;
      if (id === "parity") seeded.evidence = { kind: "parity", domain: "contextunity", dimensions: ["behavior", "failures", "authorization", "owner-paths", "lifecycle"].map((dimension) => ({ id: dimension, status: "pass", proofIds: [`${dimension}-proof`], evidenceRefs: [`test:${dimension}`] })) };
      runtime.state.receipts[id] = seeded;
    }
  }
  if (runtime.state.current !== expected) {
    assert.equal(runtime.state.current, current);
    assert.equal(runtime.state.receipts[receipt.id]?.status, current === "red" ? "expected_failure" : "pass");
    assert.deepEqual(runtime.state.blockers, []);
    for (const [key, value] of Object.entries(runtime.state.receipts[receipt.id]!.dependencies)) assert.equal(runtime.state.facts[key], value, `stale ${receipt.id}:${key}`);
    const decision = await runtime.complete(); assert.equal(decision.kind, "transition", JSON.stringify({ decision, edge: workflow.states[current]?.transitions, handoff: runtime.state.receipts.handoff }));
  }
  assert.equal(runtime.state.current, expected);
  return receipt.id;
}

const g0: Source[] = [
  { id: "map", tool: "contextunity_code_map_query", text: '{"workspace_id":"w","operation":"slice","result":{"resolution":{"status":"resolved"}}}' },
  { id: "search", tool: "contextunity_search_docs", text: '{"result":[{"score":0.42,"index_status":"ready","source_path":"docs/x.md"}]}' },
  { id: "doc", tool: "contextunity_get_doc", text: '{"source_path":"docs/x.md","chunk_count":1,"chunks":[{"content":"owner contract"}]}' },
  { id: "plan", tool: "mempalace_mempalace_search", text: '{"results":[{"authority":{"status":"current"}}]}' },
  { id: "ast", tool: "contextunity_ast_grep_search", text: '{"match_count":1}' },
];

test("workflow compiles, resolves anchors, and exposes only dedicated handoff tools", async () => {
  const workflow = await compileWorkflowFile(workflowPath);
  assert.deepEqual(workflow.states.handoff?.tools, ["contextunity_checkpoint_evidence", "contextunity_session_checkpoint", "read", "workflow_block", "workflow_complete", "workflow_status"]);
  assert.ok(workflow.states.red?.tools?.includes("contextunity_gate_command"));
  assert.ok(!workflow.states.red?.tools?.includes("bash"));
  const protectedGit = workflow.effects["protected-git"]?.when?.matches ?? "";
  assert.match("git --git-dir /repo/.git commit -m x", new RegExp(protectedGit));
  assert.match("bash -c 'git commit -m x'", new RegExp(protectedGit));
  assert.match("rm --recursive --force build", new RegExp(workflow.effects["destructive-filesystem"]?.when?.matches ?? ""));
  const runtime = await PiGovernedWorkflowRuntime.load({ workflowPath, skillRoots: [fileURLToPath(new URL("../skills", import.meta.url))], cwd: testCwd, task: { key: "CU-local" } });
  assert.match(runtime.instructions?.text ?? "", /mandatory ContextUnity G0 inventory/);
});

test("gate command returns typed exit status without turning an expected red into a tool error", async () => {
  const root = await mkdtemp(join(tmpdir(), "contextunity-gate-command-"));
  const passing = join(root, "passing_test.py");
  const failing = join(root, "failing_test.py");
  const slow = join(root, "slow_test.py");
  await writeFile(passing, "def test_passes():\n    assert True\n");
  await writeFile(failing, "def test_fails():\n    assert False\n");
  await writeFile(slow, "import time\ndef test_waits():\n    time.sleep(5)\n");
  const tool = tools().get("contextunity_gate_command")!;
  const red = await tool.execute("red-command", { kind: "red", command: `pytest -q ${failing}` }, undefined, undefined, { cwd: process.cwd() });
  const focused = await tool.execute("focused-command", { kind: "focused", command: `pytest -q ${passing}` }, undefined, undefined, { cwd: process.cwd() });
  assert.deepEqual(red.details, { kind: "red", command: `pytest -q ${failing}`, exitCode: 1 });
  assert.deepEqual(focused.details, { kind: "focused", command: `pytest -q ${passing}`, exitCode: 0 });
  await assert.rejects(() => tool.execute("bad-command", { kind: "focused", command: "false" }, undefined, undefined, { cwd: process.cwd() }), /not an allowed focused gate/);
  await assert.rejects(() => tool.execute("path-override", { kind: "focused", command: `PATH=/tmp pytest -q ${passing}` }, undefined, undefined, { cwd: process.cwd() }), /not an allowed focused gate/);
  await assert.rejects(() => tool.execute("tsx-runner", { kind: "focused", command: "npx tsx --test fixture.test.ts" }, undefined, undefined, { cwd: process.cwd() }), /not an allowed focused gate/);
  await assert.rejects(() => tool.execute("go-exec", { kind: "focused", command: "go test -exec /bin/true ./..." }, undefined, undefined, { cwd: process.cwd() }), /not an allowed focused gate/);
  await assert.rejects(() => tool.execute("timed-out", { kind: "focused", command: `pytest -q ${slow}`, timeoutSeconds: 1 }, undefined, undefined, { cwd: process.cwd() }), /gate command timed out/);
});

test("gate command scrubs inherited Go flag injection", async () => {
  const root = await mkdtemp(join(tmpdir(), "contextunity-go-env-"));
  const fakeGo = join(root, "go");
  await writeFile(fakeGo, "#!/bin/sh\n[ -z \"${GOFLAGS+x}\" ] || exit 79\nexit 0\n");
  await chmod(fakeGo, 0o755);
  const priorPath = process.env.PATH;
  const priorGoFlags = process.env.GOFLAGS;
  try {
    process.env.PATH = `${root}:${priorPath ?? ""}`;
    process.env.GOFLAGS = "-exec /bin/false";
    const result = await tools().get("contextunity_gate_command")!.execute("go-env", { kind: "focused", command: "go test ./..." }, undefined, undefined, { cwd: root });
    assert.deepEqual(result.details, { kind: "focused", command: "go test ./...", exitCode: 0 });
  } finally {
    if (priorPath === undefined) delete process.env.PATH; else process.env.PATH = priorPath;
    if (priorGoFlags === undefined) delete process.env.GOFLAGS; else process.env.GOFLAGS = priorGoFlags;
  }
});

test("matrix evidence requires current-state semantically valid owner results", async () => {
  const tool = tools().get("contextunity_matrix_quality")!;
  const value = await tool.execute("matrix", { status: "pass", rows, sourceToolCallIds: g0.map((item) => item.id) }, undefined, undefined, context("g0", g0));
  assert.equal(value.details.receipt.evidence.kind, "matrix_quality");
  assert.match(value.details.receipt.refs[1], /^pi-tool:run-current:g0:7:/);
  await assert.rejects(() => tool.execute("matrix", { status: "pass", rows, sourceToolCallIds: g0.map((item) => item.id) }, undefined, undefined, context("g0", g0.map((item) => item.id === "search" ? { ...item, text: "[]" } : item))), /non-zero ready/);
  await assert.rejects(() => tool.execute("matrix", { status: "pass", rows, sourceToolCallIds: g0.map((item) => item.id) }, undefined, undefined, context("g0", [], g0)), /missing successful current-g0/);
});

test("gate adapter binds command, state, exit and receipt extraction", async () => {
  const tool = tools().get("contextunity_gate_evidence")!;
  const red = { id: "red-test", tool: "contextunity_gate_command", input: { kind: "red", command: "uv run pytest tests/test_x.py -q" }, details: { exitCode: 1 } };
  const value = await tool.execute("gate", { kind: "red", sourceToolCallId: red.id, proofId: "red-proof" }, undefined, undefined, context("red", [red]));
  assert.equal(value.details.receipt.status, "expected_failure");
  assert.equal(await transitionWithReceipt("contextunity_gate_evidence", value.details, "red", "implement"), "focused_red");
  const fake = { id: "fake", tool: "contextunity_gate_command", input: { kind: "red", command: "false # pytest" }, details: { exitCode: 1 } };
  await assert.rejects(() => tool.execute("gate", { kind: "red", sourceToolCallId: fake.id, proofId: "fake" }, undefined, undefined, context("red", [fake])), /not an allowed red gate/);
  const missingExit = { id: "missing-exit", tool: "contextunity_gate_command", input: { kind: "red", command: "pytest tests/test_x.py -q" }, details: { exitCode: null } };
  await assert.rejects(() => tool.execute("gate", { kind: "red", sourceToolCallId: missingExit.id, proofId: "missing-exit" }, undefined, undefined, context("red", [missingExit])), /integer exit code/);
  const focused = { id: "focused", tool: "contextunity_gate_command", input: { kind: "focused", command: "pytest tests/test_x.py -q" }, details: { exitCode: 0 } };
  const focusedValue = await tool.execute("gate", { kind: "focused", sourceToolCallId: focused.id, proofId: "focused" }, undefined, undefined, context("focused", [focused]));
  assert.equal(await transitionWithReceipt("contextunity_gate_evidence", focusedValue.details, "focused", "parity"), "focused_green");
  const release = { id: "release", tool: "contextunity_gate_command", input: { kind: "release", command: "CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push" }, details: { exitCode: 0 } };
  const releaseValue = await tool.execute("gate", { kind: "release", sourceToolCallId: release.id, proofId: "release" }, undefined, undefined, context("release", [release]));
  assert.equal(await transitionWithReceipt("contextunity_gate_evidence", releaseValue.details, "release", "review"), "release_gate");
});

test("parity dimensions are fixed and each require current-state proof", async () => {
  const tool = tools().get("contextunity_parity")!; const proofs = ["behavior", "failures", "authorization", "lifecycle"].map((id) => ({ id: `${id}-call`, tool: "contextunity_gate_command", input: { kind: "focused", command: `pytest tests/test_${id}.py -q` }, details: { exitCode: 0 } } as Source)).concat([{ id: "owner-paths-call", tool: "contextunity_code_map_query", text: '{"workspace_id":"w","operation":"slice","result":{"resolution":{"status":"resolved"}}}' }]);
  const dimensions = ["behavior", "failures", "authorization", "owner-paths", "lifecycle"].map((id) => ({ id, status: "pass", proofIds: [`${id}-proof`], sourceToolCallIds: [`${id}-call`] }));
  const value = await tool.execute("parity", { status: "pass", domain: "contextunity", dimensions }, undefined, undefined, context("parity", proofs));
  assert.equal(value.details.receipt.evidence.dimensions.length, 5);
  assert.equal(await transitionWithReceipt("contextunity_parity", value.details, "parity", "release"), "parity");
  await assert.rejects(() => tool.execute("parity", { status: "pass", domain: "contextunity", dimensions: dimensions.map((item) => ({ ...item, sourceToolCallIds: ["behavior-call"] })) }, undefined, undefined, context("parity", proofs)), /reused across dimensions/);
});

test("consumer review state accepts the real clean terminal lifecycle", async () => {
  const workflow = await compileWorkflowFile(workflowPath); const runtime = await PiGovernedWorkflowRuntime.load({ workflowPath, skillRoots: [fileURLToPath(new URL("../skills", import.meta.url))], cwd: testCwd, task: { key: "CU-local" }, facts: { "changed-set": "sha256:test" } });
  runtime.state = { ...runtime.state, current: "review" };
  const receipt = derivePiReviewReceipts({ reviewId: "r", phase: "closed", outcome: "completed", ledger: { schema: "review-ledger/v2", reviewId: "r", updatedAt: "2026-07-20T00:00:00.000Z", items: [{ id: "F-1", severity: "medium", file: "src/index.ts", line: 1, claim: "fixed", evidence: "proof", foundBy: ["reviewer"], status: "fixed" }] }, rounds: [] }, workflow, runtime.state, { action: "close", reviewId: "r", projection: { schema: "pi-review-projection/v1", reviewId: "r", runId: runtime.state.run.id, workflowDigest: workflow.digest, stateRevision: runtime.state.revision, scopeDigest: String(runtime.state.facts["changed-set"]) } })[0];
  assert.equal(receipt?.id, "review_terminal"); runtime.recordReceipt(receipt!); assert.equal((await runtime.complete()).kind, "transition"); assert.equal(runtime.state.current, "post_review_focused");
});

test("checkpoint adapter accepts only clean current handoff receipt", async () => {
  const tool = tools().get("contextunity_checkpoint_evidence")!;
  const checkpoint = { id: "checkpoint", tool: "contextunity_session_checkpoint", text: JSON.stringify({ workspace_id: "w", changed_set_fingerprint: "sha256:x", terminal_state: "succeeded", blockers: [], unowned_path_count: 0, code_map: { status: "skipped" }, documentation: { status: "skipped" } }) };
  const value = await tool.execute("handoff", { sourceToolCallId: checkpoint.id }, undefined, undefined, context("handoff", [checkpoint]));
  assert.equal(value.details.receipt.kind, "contextunity-handoff");
  assert.equal(await transitionWithReceipt("contextunity_checkpoint_evidence", value.details, "handoff", "closed"), "handoff");
  await assert.rejects(() => tool.execute("handoff", { sourceToolCallId: checkpoint.id }, undefined, undefined, context("handoff", [{ ...checkpoint, text: JSON.stringify({ ...JSON.parse(checkpoint.text), terminal_state: "pending" }) }])), /not clean and terminal/);
  await assert.rejects(() => tool.execute("handoff", { sourceToolCallId: checkpoint.id }, undefined, undefined, context("handoff", [{ ...checkpoint, text: '{"terminal_state":"succeeded","blockers":[],"unowned_path_count":0}' }])), /not clean and terminal/);
});
