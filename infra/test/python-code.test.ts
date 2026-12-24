import { readdirSync } from 'node:fs';
import { App, Stack } from 'aws-cdk-lib';
import { Architecture, Function } from 'aws-cdk-lib/aws-lambda';
import { PYTHON, pythonCode } from '../lib/python-code';

test('each function gets its own package', () => {
  const app = new App();
  const stack = new Stack(app, 'Test');
  const include = {
    First: { tcg_api: 'functions/api/tcg_api' },
    Second: { tcg_shared: 'functions/shared/tcg_shared' },
  };
  for (const [id, folders] of Object.entries(include)) {
    new Function(stack, id, {
      runtime: PYTHON,
      architecture: Architecture.ARM_64,
      handler: 'unused',
      code: pythonCode({ include: folders }),
    });
  }

  const { directory } = app.synth();
  const packages = readdirSync(directory)
    .filter((name) => /^asset\.[0-9a-f]+$/.test(name))
    .map((name) => readdirSync(`${directory}/${name}`));
  expect(packages.sort()).toEqual([['tcg_api'], ['tcg_shared']]);
});
