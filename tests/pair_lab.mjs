// Evaluated by Node in the Lab image, from the Lab's working directory.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runnerImport } from 'vite';

const load = async (path) => (await runnerImport(path, { configFile: false })).module;
const { METACENTRUM } = await load('./shared/metacentrum.ts');
const input = JSON.parse(readFileSync(0, 'utf8'));

if (input.plans) {
  const { executionPlan } = await load('./shared/execution-plan.ts');
  for (const [id, reply] of Object.entries(input.plans)) {
    const plan = executionPlan.parse(reply);
    assert.equal(plan.run_id, id);
    assert.equal(plan.emulation.namespace, METACENTRUM.namespace);
    assert.ok(plan.jobs.some((job) => job.name === 'unified-report'));
  }
} else {
  const { planLaunch } = await load('./server/submit-run.ts');
  const { remoteSource } = await load('./server/frontend.ts');
  const { apiOperations } = await load('./shared/api-contract.ts');
  const { RUN_LAYOUT } = await load('./shared/runs.ts');
  const launches = [];
  for (const [blocksciWorkflow, s3Secret] of [['combined', 'per-run'], ['reusable', 'existing']]) {
    const { operation } = await planLaunch({
      runId: 'compat-' + blocksciWorkflow,
      launcher: 'direct',
      scenario: {
        name: 'compat', rounds: 2, blocks: 0, default_version: '2.6.0',
        wallets: Array.from({ length: 10 }, () => ({ funds: [1000000] })),
      },
      options: { analysis: true, blocksci: true, blocksciWorkflow },
    }, { namespace: METACENTRUM.namespace, s3Secret });
    launches.push(operation);
  }
  console.log(JSON.stringify({
    program: remoteSource(), layout: RUN_LAYOUT, preview: 'run_plan' in apiOperations, launches,
  }));
}
