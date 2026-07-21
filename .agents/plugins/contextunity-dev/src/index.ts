import { createHash } from "node:crypto";
import { spawn } from "node:child_process";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import {
  matrixQualityError,
  parityError,
  type MatrixQualityEvidence,
  type MatrixQualityRow,
  type ParityDimension,
  type ParityEvidence,
  type ReceiptStatus,
} from "@contextunity/pi-governed-workflow";
import { Type } from "typebox";

const strings = Type.Array(Type.String({ minLength: 1, maxLength: 4096 }), { maxItems: 128 });
const receiptStatuses = ["pass", "blocked"] as const;
const PARITY_DIMENSIONS = ["behavior", "failures", "authorization", "owner-paths", "lifecycle"] as const;
const REQUIRED_G0_TOOLS = [
  "contextunity_code_map_query", "contextunity_search_docs", "contextunity_get_doc",
  "mempalace_mempalace_search", "contextunity_ast_grep_search",
] as const;
const STATE_ENTRY = "pi-governed-workflow/state-v1";
const DEFAULT_GATE_TIMEOUT_SECONDS = 300;
const MAX_GATE_TIMEOUT_SECONDS = 3_600;

const matrixRowSchema = Type.Object({
  id: Type.String({ minLength: 1, maxLength: 128 }),
  treatment: StringEnum(["change", "prove_unchanged", "linked_defer", "n_a", "unknown"] as const),
  critical: Type.Boolean(), ownerPaths: strings,
  invariant: Type.String({ maxLength: 4096 }), negativeScenarioIds: strings,
  plannedProofIds: strings, reviewScopePaths: strings,
}, { additionalProperties: false });
const parityDimensionSchema = Type.Object({
  id: StringEnum(PARITY_DIMENSIONS),
  status: StringEnum(["pass", "fail", "blocked", "unavailable"] as const),
  proofIds: strings,
  sourceToolCallIds: Type.Array(Type.String({ minLength: 1, maxLength: 256 }), { minItems: 1, maxItems: 128 }),
}, { additionalProperties: false });

type BranchEntry = { type?: string; customType?: string; data?: unknown; message?: unknown };
type Observation = { id: string; tool: string; input: Record<string, unknown>; details: unknown; text: string; isError: boolean };

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") return `{${Object.entries(value as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => `${JSON.stringify(k)}:${canonical(v)}`).join(",")}}`;
  return JSON.stringify(value);
}
function digest(kind: string, value: unknown): string {
  return `${kind}:sha256:${createHash("sha256").update(canonical(value)).digest("hex")}`;
}
function workflowWindow(ctx: ExtensionContext, expectedState: string | string[]): { entries: BranchEntry[]; runId: string; revision: number; state: string } {
  const expectedStates = Array.isArray(expectedState) ? expectedState : [expectedState];
  const branch = ctx.sessionManager.getBranch() as BranchEntry[];
  for (let index = branch.length - 1; index >= 0; index -= 1) {
    const entry = branch[index];
    const data = entry?.data as { current?: unknown; revision?: unknown; run?: { id?: unknown } } | undefined;
    if (entry?.type !== "custom" || entry.customType !== STATE_ENTRY || !data) continue;
    if (!expectedStates.includes(String(data.current)) || typeof data.revision !== "number" || typeof data.run?.id !== "string") {
      throw new Error(`current governed state is not ${expectedStates.join("|")}`);
    }
    return { entries: branch.slice(index + 1), runId: data.run.id, revision: data.revision, state: String(data.current) };
  }
  throw new Error(`missing governed state marker for ${expectedStates.join("|")}`);
}
function observations(ctx: ExtensionContext, expectedState: string | string[]): { values: Map<string, Observation>; runId: string; revision: number; state: string } {
  const window = workflowWindow(ctx, expectedState);
  const calls = new Map<string, { tool: string; input: Record<string, unknown> }>();
  const values = new Map<string, Observation>();
  for (const entry of window.entries) {
    const message = entry.message as { role?: string; content?: unknown; toolCallId?: string; toolName?: string; details?: unknown; isError?: boolean } | undefined;
    if (entry.type !== "message" || !message) continue;
    if (message.role === "assistant" && Array.isArray(message.content)) {
      for (const block of message.content as Array<{ type?: string; id?: string; name?: string; arguments?: unknown }>) {
        if (block.type === "toolCall" && typeof block.id === "string" && typeof block.name === "string") {
          calls.set(block.id, { tool: block.name, input: block.arguments && typeof block.arguments === "object" ? block.arguments as Record<string, unknown> : {} });
        }
      }
    }
    if (message.role === "toolResult" && typeof message.toolCallId === "string" && typeof message.toolName === "string") {
      const call = calls.get(message.toolCallId);
      const text = Array.isArray(message.content) ? (message.content as Array<{ type?: string; text?: string }>).filter((b) => b.type === "text").map((b) => b.text ?? "").join("\n") : "";
      values.set(message.toolCallId, { id: message.toolCallId, tool: message.toolName, input: call?.input ?? {}, details: message.details, text, isError: message.isError !== false });
    }
  }
  return { values, runId: window.runId, revision: window.revision, state: window.state };
}
function selectedObservations(ctx: ExtensionContext, expectedState: string | string[], ids: string[]): { selected: Observation[]; refs: string[] } {
  const { values, runId, revision, state } = observations(ctx, expectedState);
  const selected = [...new Set(ids)].map((id) => {
    const value = values.get(id);
    if (!value || value.isError) throw new Error(`missing successful current-${state} source tool result ${id}`);
    return value;
  });
  return { selected, refs: selected.map((value) => `pi-tool:${runId}:${state}:${revision}:${value.id}:${value.tool}`) };
}
function parsedValue(text: string): unknown { try { return JSON.parse(text); } catch { return undefined; } }
function record(value: unknown): Record<string, unknown> | undefined { return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : undefined; }
function assertG0Semantics(selected: Observation[]): void {
  for (const tool of REQUIRED_G0_TOOLS) if (!selected.some((value) => value.tool === tool)) throw new Error(`missing required source tool ${tool}`);
  const value = (tool: string) => parsedValue(selected.find((item) => item.tool === tool)?.text ?? "");
  const map = record(value("contextunity_code_map_query")); const mapResult = record(map?.result); const resolution = record(mapResult?.resolution);
  const doctorHealthy = map?.operation === "doctor" && Array.isArray(mapResult?.parse_errors) && mapResult.parse_errors.length === 0 && !!record(mapResult?.quality);
  if (typeof map?.workspace_id !== "string" || !map.workspace_id.trim() || !new Set(["slice", "doctor", "query", "impact", "neighbors", "path"]).has(String(map.operation)) || (!doctorHealthy && resolution?.status !== "resolved")) throw new Error("Code Map evidence is not current and resolved");
  const search = record(value("contextunity_search_docs")); const searchResults = Array.isArray(search?.result) ? search.result : [];
  const readySources = searchResults.flatMap((item) => { const hit = record(item); return Number(hit?.score) > 0 && hit?.index_status === "ready" && typeof hit.source_path === "string" ? [hit.source_path] : []; });
  if (!readySources.length) throw new Error("Forge documentation search has no non-zero ready result");
  const doc = record(value("contextunity_get_doc")); const chunks = Array.isArray(doc?.chunks) ? doc.chunks : [];
  if (typeof doc?.source_path !== "string" || !readySources.includes(doc.source_path) || Number(doc.chunk_count) < 1 || !chunks.some((item) => typeof record(item)?.content === "string" && String(record(item)?.content).trim().length > 0)) throw new Error("Forge documentation read does not match the ready indexed source");
  const planner = record(value("mempalace_mempalace_search")); const plannerResults = Array.isArray(planner?.results) ? planner.results : [];
  if (!plannerResults.some((item) => record(record(item)?.authority)?.status === "current")) throw new Error("Planner evidence authority is not current");
  const ast = record(value("contextunity_ast_grep_search")); if (Number(ast?.match_count) < 1) throw new Error("structural evidence has no match");
}
function result(kind: string, status: ReceiptStatus, evidence: MatrixQualityEvidence | ParityEvidence | Record<string, unknown>, refs: string[]) {
  const allRefs = [digest(kind, evidence), ...new Set(refs)];
  return { content: [{ type: "text" as const, text: `${kind} evidence accepted (${allRefs[0]})` }], details: { receipt: { kind, status, evidence, refs: allRefs } } };
}
function gateCommandAllowed(kind: string, command: string): boolean {
  const trimmed = command.trim();
  if (/[;&|#\n`'"<>\\]/.test(trimmed) || trimmed.includes("$(")) return false;
  if (kind === "release") return /^(?:CU_REQUIRE_LIVE=1 )?\.\/scripts\/hooks\/pre-push$/.test(trimmed);
  if (!/^(?:uv\s+run(?:\s+--all-packages)?\s+pytest|pytest|npm\s+(?:run\s+)?test|cargo\s+test|go\s+test)(?:\s|$)/.test(trimmed)) return false;
  // `go test -exec` and `-toolexec` replace the test/build binary with an arbitrary executable.
  return !/(?:^|\s)-{1,2}(?:exec|toolexec)(?:=|\s|$)/.test(trimmed);
}
function parsedObject(text: string): Record<string, unknown> | undefined { return record(parsedValue(text)); }
function gateExitCode(source: Observation): number {
  const exitCode = record(source.details)?.exitCode;
  if (!Number.isInteger(exitCode) || Number(exitCode) < 0) throw new Error("gate command did not report an integer exit code");
  return Number(exitCode);
}
function gateCommandParts(command: string): { executable: string; args: string[]; environment: NodeJS.ProcessEnv } {
  const tokens = command.trim().split(/\s+/);
  const environment: NodeJS.ProcessEnv = { ...process.env };
  if (tokens[0] === "CU_REQUIRE_LIVE=1") {
    environment.CU_REQUIRE_LIVE = "1";
    tokens.shift();
  }
  const executable = tokens.shift();
  if (!executable) throw new Error("gate command is empty");
  return { executable, args: tokens, environment };
}
async function executeGateCommand(kind: string, command: string, cwd: string, timeoutSeconds = DEFAULT_GATE_TIMEOUT_SECONDS, signal?: AbortSignal): Promise<number> {
  if (!gateCommandAllowed(kind, command)) throw new Error(`command is not an allowed ${kind} gate`);
  if (!Number.isInteger(timeoutSeconds) || timeoutSeconds < 1 || timeoutSeconds > MAX_GATE_TIMEOUT_SECONDS) throw new Error(`gate timeout must be an integer from 1 through ${MAX_GATE_TIMEOUT_SECONDS} seconds`);
  if (signal?.aborted) throw new Error("gate command cancelled");
  const { executable, args, environment } = gateCommandParts(command);
  if (executable === "go" && args[0] === "test") {
    // Go reads flags from both GOFLAGS and its per-user GOENV config; neither is part of the approved argv.
    delete environment.GOFLAGS;
    delete environment.GOENV;
    delete environment.GO_TEST_FLAGS;
  }
  return await new Promise<number>((resolve, reject) => {
    let settled = false;
    let ending: "cancelled" | "timeout" | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const child = spawn(executable, args, {
      cwd, env: environment, shell: false, stdio: "ignore", detached: process.platform !== "win32",
    });
    const send = (processSignal: NodeJS.Signals) => {
      if (child.pid && process.platform !== "win32") {
        try { process.kill(-child.pid, processSignal); return; } catch { /* group already exited */ }
      }
      if (child.exitCode === null) child.kill(processSignal);
    };
    const groupAlive = () => {
      if (!child.pid) return false;
      if (process.platform === "win32") return child.exitCode === null;
      try { process.kill(-child.pid, 0); return true; } catch { return false; }
    };
    const terminate = async () => {
      send("SIGTERM");
      const deadline = Date.now() + 250;
      while (groupAlive() && Date.now() < deadline) await new Promise((done) => setTimeout(done, 25));
      if (!groupAlive()) return true;
      send("SIGKILL");
      const killDeadline = Date.now() + 750;
      while (groupAlive() && Date.now() < killDeadline) await new Promise((done) => setTimeout(done, 25));
      return !groupAlive();
    };
    const finish = (result: () => void) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
      result();
    };
    const abort = () => {
      ending = "cancelled";
      void terminate().then(() => finish(() => reject(new Error("gate command cancelled"))));
    };
    signal?.addEventListener("abort", abort, { once: true });
    timer = setTimeout(() => {
      ending = "timeout";
      void terminate().then((terminated) => finish(() => reject(new Error(terminated ? "gate command timed out" : "gate command termination was not confirmed"))));
    }, timeoutSeconds * 1_000);
    child.once("error", (error) => finish(() => reject(error)));
    child.once("close", (code) => {
      if (ending) return;
      finish(() => code === null ? reject(new Error("gate command exited without a code")) : resolve(code));
    });
  });
}

export default function contextUnityDevExtension(pi: ExtensionAPI): void {
  pi.registerTool({ name: "contextunity_matrix_quality", label: "ContextUnity Matrix Quality", description: "Validate current-state ContextUnity G0 owner evidence and typed matrix rows.", parameters: Type.Object({ status: StringEnum(receiptStatuses), rows: Type.Array(matrixRowSchema, { minItems: 1, maxItems: 128 }), sourceToolCallIds: Type.Array(Type.String({ minLength: 1, maxLength: 256 }), { minItems: 5, maxItems: 128 }) }, { additionalProperties: false }), async execute(_id, params, _signal, _update, ctx) {
    const status = params.status as ReceiptStatus; const sources = selectedObservations(ctx, "g0", params.sourceToolCallIds); assertG0Semantics(sources.selected);
    const evidence: MatrixQualityEvidence = { kind: "matrix_quality", rows: params.rows.map((row) => ({ ...row, evidenceRefs: sources.refs })) as MatrixQualityRow[] };
    const error = matrixQualityError(evidence, status); if (error) throw new Error(error); return result("contextunity-matrix", status, evidence, sources.refs);
  }});
  pi.registerTool({ name: "contextunity_gate_command", label: "ContextUnity Gate Command", description: "Run one bounded gate command and return its typed exit status without turning an expected red exit into a tool error.", parameters: Type.Object({ kind: StringEnum(["red", "focused", "release"] as const), command: Type.String({ minLength: 1, maxLength: 4096 }), timeoutSeconds: Type.Optional(Type.Integer({ minimum: 1, maximum: MAX_GATE_TIMEOUT_SECONDS })) }, { additionalProperties: false }), async execute(_id, params, signal, _update, ctx) {
    const kind = String(params.kind); const command = String(params.command); const timeoutSeconds = params.timeoutSeconds ?? DEFAULT_GATE_TIMEOUT_SECONDS;
    const exitCode = await executeGateCommand(kind, command, ctx.cwd, timeoutSeconds, signal);
    return { content: [{ type: "text" as const, text: `ContextUnity ${kind} gate exited ${exitCode}` }], details: { kind, command, exitCode } };
  }});
  pi.registerTool({ name: "contextunity_gate_evidence", label: "ContextUnity Gate Evidence", description: "Validate one current-state ContextUnity gate-command result before issuing gate evidence.", parameters: Type.Object({ kind: StringEnum(["red", "focused", "release"] as const), sourceToolCallId: Type.String({ minLength: 1, maxLength: 256 }), proofId: Type.String({ minLength: 1, maxLength: 256 }) }, { additionalProperties: false }), async execute(_id, params, _signal, _update, ctx) {
    const gateStates = params.kind === "focused" ? ["focused", "post_review_focused"] : params.kind === "release" ? ["release", "post_review_release"] : ["red"];
    const sources = selectedObservations(ctx, gateStates, [params.sourceToolCallId]); const source = sources.selected[0]!;
    if (source.tool !== "contextunity_gate_command") throw new Error("gate source must be contextunity_gate_command");
    if (source.input.kind !== params.kind) throw new Error(`gate source kind must be ${params.kind}`);
    const command = String(source.input.command ?? ""); const exitCode = gateExitCode(source);
    if (!gateCommandAllowed(params.kind, command)) throw new Error(`command is not an allowed ${params.kind} gate`);
    if ((params.kind === "red" && exitCode !== 1) || (params.kind !== "red" && exitCode !== 0)) throw new Error(`unexpected ${params.kind} gate exit ${exitCode}`);
    const status = params.kind === "red" ? "expected_failure" : "pass"; const evidence = { kind: params.kind, commandDigest: digest("command", command), exitCode, proofId: params.proofId };
    return result(`contextunity-${params.kind}-gate`, status as ReceiptStatus, evidence, sources.refs);
  }});
  pi.registerTool({ name: "contextunity_parity", label: "ContextUnity Parity", description: "Validate fixed ContextUnity parity dimensions using current parity-state tool results.", parameters: Type.Object({ status: StringEnum(receiptStatuses), domain: Type.String({ minLength: 1, maxLength: 128 }), dimensions: Type.Array(parityDimensionSchema, { minItems: 5, maxItems: 5 }) }, { additionalProperties: false }), async execute(_id, params, _signal, _update, ctx) {
    const status = params.status as ReceiptStatus; const used = new Set<string>();
    const requiredTools: Record<string, Set<string>> = {
      behavior: new Set(["contextunity_gate_command"]), failures: new Set(["contextunity_gate_command"]), authorization: new Set(["contextunity_gate_command"]), lifecycle: new Set(["contextunity_gate_command"]),
      "owner-paths": new Set(["contextunity_code_map_query", "contextunity_ast_grep_search"]),
    };
    const dimensions = params.dimensions.map(({ sourceToolCallIds, ...dimension }) => {
      for (const id of sourceToolCallIds) { if (used.has(id)) throw new Error(`parity source tool result reused across dimensions: ${id}`); used.add(id); }
      const sources = selectedObservations(ctx, ["parity", "post_review_parity"], sourceToolCallIds);
      if (sources.selected.some((item) => !requiredTools[dimension.id]?.has(item.tool))) throw new Error(`invalid ${dimension.id} parity proof tool`);
      for (const item of sources.selected.filter((source) => source.tool === "contextunity_gate_command")) {
        if (item.input.kind !== "focused" || gateExitCode(item) !== 0 || !gateCommandAllowed("focused", String(item.input.command ?? ""))) throw new Error(`invalid ${dimension.id} parity test proof`);
      }
      return { ...dimension, evidenceRefs: sources.refs };
    }) as ParityDimension[];
    const evidence: ParityEvidence = { kind: "parity", domain: params.domain, dimensions }; const error = parityError(evidence, status, PARITY_DIMENSIONS); if (error) throw new Error(error);
    return result("contextunity-parity", status, evidence, dimensions.flatMap((item) => item.evidenceRefs));
  }});
  pi.registerTool({ name: "contextunity_checkpoint_evidence", label: "ContextUnity Checkpoint Evidence", description: "Validate one current handoff-state Forge checkpoint result.", parameters: Type.Object({ sourceToolCallId: Type.String({ minLength: 1, maxLength: 256 }) }, { additionalProperties: false }), async execute(_id, params, _signal, _update, ctx) {
    const sources = selectedObservations(ctx, "handoff", [params.sourceToolCallId]); const source = sources.selected[0]!; if (source.tool !== "contextunity_session_checkpoint") throw new Error("handoff source must be contextunity_session_checkpoint");
    const receipt = parsedObject(source.text); if (!receipt) throw new Error("checkpoint result is not structured JSON"); const terminal = receipt.terminal_state; const blockers = receipt.blockers; const unowned = receipt.unowned_path_count;
    const codeMap = record(receipt.code_map); const documentation = record(receipt.documentation);
    if (typeof receipt.workspace_id !== "string" || !receipt.workspace_id.trim() || typeof receipt.changed_set_fingerprint !== "string" || !receipt.changed_set_fingerprint.trim() || !Array.isArray(blockers)
      || !Number.isInteger(unowned) || !codeMap || !new Set(["queued", "skipped"]).has(String(codeMap.status)) || !documentation || !new Set(["queued", "skipped"]).has(String(documentation.status))
      || !new Set(["succeeded", "not_applicable"]).has(String(terminal)) || blockers.length > 0 || Number(unowned) !== 0) throw new Error("checkpoint is not clean and terminal");
    const refs = [...sources.refs, `workspace:${String(receipt.workspace_id)}`, `changed-set:${String(receipt.changed_set_fingerprint)}`]; return result("contextunity-handoff", "pass", receipt, refs);
  }});
}
