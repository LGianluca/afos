import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { afosApi } from "../src/lib/api/afosApiClient.ts";
import { createMutationController } from "../src/lib/api/mutationController.ts";

const ids = {
  organization: "00000000-0000-0000-0000-000000000001",
  workspace: "00000000-0000-0000-0000-000000000002",
  project: "00000000-0000-0000-0000-000000000003",
  dossier: "00000000-0000-0000-0000-000000000004",
  document: "00000000-0000-0000-0000-000000000005",
};

const operations = [
  ["conversation.create", "POST", () => afosApi.conversations.create(ids.organization, ids.workspace, ids.document)],
  ["conversation.send", "POST", () => afosApi.conversations.send(ids.organization, ids.workspace, ids.document, ids.document, "test")],
  ["conversation.generate", "POST", () => afosApi.conversations.generate(ids.organization, ids.workspace, ids.document, ids.document, ids.document)],
  ["project.create", "POST", () => afosApi.projects.create(ids.organization, ids.workspace, { display_name: "Progetto" })],
  ["project.update", "PATCH", () => afosApi.projects.update(ids.organization, ids.workspace, ids.project, { display_name: "Aggiornato" })],
  ["project.archive", "DELETE", () => afosApi.projects.archive(ids.organization, ids.workspace, ids.project)],
  ["dossier.create", "POST", () => afosApi.intake.createDossier(ids.organization, ids.workspace, ids.project, { display_name: "Dossier" })],
  ["dossier.update", "PATCH", () => afosApi.intake.updateDossier(ids.organization, ids.workspace, ids.project, ids.dossier, { display_name: "Aggiornato" })],
  ["dossier.archive", "DELETE", () => afosApi.intake.archiveDossier(ids.organization, ids.workspace, ids.project, ids.dossier)],
  ["document.upload.initialize", "POST", () => afosApi.intake.initializeDocumentUpload(ids.organization, ids.workspace, ids.project, ids.dossier, {
    display_name: "Preventivo",
    media_type: "application/pdf",
    byte_size: 42,
    sha256_digest: "a".repeat(64),
  })],
  ["document.archive", "DELETE", () => afosApi.intake.archiveDocument(ids.organization, ids.workspace, ids.project, ids.dossier, ids.document)],
  ["governed-evaluation.create", "POST", () => afosApi.governedEvaluation.create(ids.organization, ids.workspace, ids.project, ids.dossier, { facts: [] })],
];

function response(status, body = { ok: true }) {
  return status === 204
    ? new Response(null, { status })
    : new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
}

function harness() {
  const state = {
    busy: [],
    errors: [],
    retries: [],
    unauthorized: 0,
  };
  const controller = createMutationController({
    onBusy: (value) => state.busy.push(value),
    onError: (value) => state.errors.push(value),
    onRetry: (value) => state.retries.push(value),
    onUnauthorized: () => { state.unauthorized += 1; },
  });
  return { controller, state };
}

const originalFetch = globalThis.fetch;
try {
  for (const [name, method, operation] of operations) {
    const calls = [];
    globalThis.fetch = async (url, init) => {
      calls.push({ url, init });
      return response(method === "DELETE" ? 204 : 200);
    };
    const { controller, state } = harness();
    await controller.run(async () => { await operation(); });
    assert.equal(calls.length, 1, `${name}: duplicate nominal request`);
    assert.equal(calls[0].init.method, method, `${name}: method`);
    assert.deepEqual(state.busy, [true, false], `${name}: busy success`);
    assert.equal(state.errors.at(-1), null, `${name}: nominal error state`);
  }

  const representatives = [
    ["project", () => afosApi.projects.create(ids.organization, ids.workspace, { display_name: "P" })],
    ["dossier", () => afosApi.intake.updateDossier(ids.organization, ids.workspace, ids.project, ids.dossier, { display_name: "D" })],
    ["document", () => afosApi.intake.initializeDocumentUpload(ids.organization, ids.workspace, ids.project, ids.dossier, {
      display_name: "Doc", media_type: "application/pdf", byte_size: 1, sha256_digest: "b".repeat(64),
    })],
    ["governed-evaluation", () => afosApi.governedEvaluation.create(ids.organization, ids.workspace, ids.project, ids.dossier, { facts: [] })],
  ];
  const expectedKinds = new Map([
    [401, "UNAUTHORIZED"],
    [403, "FORBIDDEN"],
    [404, "NOT_FOUND"],
    [409, "CONFLICT"],
    [500, "INTERNAL"],
    [503, "UNAVAILABLE"],
  ]);

  for (const [category, operation] of representatives) {
    for (const [status, kind] of expectedKinds) {
      let calls = 0;
      globalThis.fetch = async () => {
        calls += 1;
        return response(status, {
          schema_version: "hostile",
          code: "UPSTREAM_DETAIL",
          message: "secret payload https://internal.invalid/ stack",
        });
      };
      const { controller, state } = harness();
      await controller.run(async () => { await operation(); });
      assert.equal(calls, 1, `${category}/${status}: request count`);
      assert.deepEqual(state.busy, [true, false], `${category}/${status}: busy error`);
      const error = state.errors.at(-1);
      assert.equal(error.kind, kind, `${category}/${status}: mapped kind`);
      assert.doesNotMatch(error.message, /secret|payload|internal\.invalid|stack/i);
      assert.equal(state.unauthorized, status === 401 ? 1 : 0, `${category}/${status}: auth redirect`);
      assert.equal(Boolean(state.retries.at(-1)), status === 503, `${category}/${status}: retry availability`);
    }

    const { controller, state } = harness();
    await controller.run(async () => {
      throw new Error("secret stack https://internal.invalid/");
    });
    assert.equal(state.errors.at(-1).kind, "UNEXPECTED", `${category}: unexpected kind`);
    assert.doesNotMatch(state.errors.at(-1).message, /secret|internal\.invalid|stack/i);
    assert.deepEqual(state.busy, [true, false], `${category}: unexpected busy`);

    let release;
    let calls = 0;
    globalThis.fetch = async () => {
      calls += 1;
      await new Promise((resolve) => { release = resolve; });
      return response(200);
    };
    const duplicate = harness();
    const first = duplicate.controller.run(async () => { await operation(); });
    assert.equal(duplicate.controller.isBusy(), true, `${category}: busy during request`);
    const second = duplicate.controller.run(async () => { await operation(); });
    assert.equal(calls, 1, `${category}: concurrent duplicate blocked`);
    release();
    await Promise.all([first, second]);
    assert.equal(duplicate.controller.isBusy(), false, `${category}: busy restored`);

    let attempts = 0;
    globalThis.fetch = async () => {
      attempts += 1;
      return attempts === 1 ? response(503, { message: "hidden" }) : response(200);
    };
    const retryable = harness();
    await retryable.controller.run(async () => { await operation(); });
    const retry = retryable.state.retries.at(-1);
    assert.equal(typeof retry, "function", `${category}: retry callback`);
    await retry();
    assert.equal(attempts, 2, `${category}: retry executed once`);
    assert.equal(retryable.controller.isBusy(), false, `${category}: retry busy restored`);
  }

  const alertSource = await readFile(
    new URL("../src/lib/components/mutationAlert/mutationAlert.tsx", import.meta.url),
    "utf8",
  );
  assert.match(alertSource, /role="alert"/);
  assert.match(alertSource, /type="button"/);
  assert.doesNotMatch(alertSource, /error\.(?:payload|stack)|caught|detail/i);
} finally {
  globalThis.fetch = originalFetch;
}

console.log("Mutation component-handler checks passed");
