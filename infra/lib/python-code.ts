import { execFileSync } from 'node:child_process';
import { cpSync } from 'node:fs';
import * as path from 'node:path';
import { AssetHashType } from 'aws-cdk-lib';
import { Code, Runtime } from 'aws-cdk-lib/aws-lambda';

const REPO = path.join(__dirname, '..', '..');

export const PYTHON = Runtime.PYTHON_3_14;

export interface PythonCodeProps {
  readonly requirements?: string;
  readonly include: Record<string, string>;
}

export function pythonCode({ requirements, include }: PythonCodeProps): Code {
  return Code.fromAsset(path.join(REPO, 'functions'), {
    // Hash the finished package, so Lambda is only updated when its contents change.
    assetHashType: AssetHashType.OUTPUT,
    bundling: {
      image: PYTHON.bundlingImage,
      environment: { CONTENTS: JSON.stringify({ requirements, include }) },
      local: {
        tryBundle(outputDir: string): boolean {
          if (requirements) installForLambda(path.join(REPO, requirements), outputDir);
          for (const [target, source] of Object.entries(include)) {
            cpSync(path.join(REPO, source), path.join(outputDir, target), {
              recursive: true,
              filter: (file) => path.basename(file) !== '__pycache__',
            });
          }
          return true;
        },
      },
    },
  });
}

function installForLambda(requirements: string, outputDir: string): void {
  execFileSync(
    'python3',
    [
      '-m', 'pip', 'install',
      '--requirement', requirements,
      '--target', outputDir,
      '--platform', 'manylinux2014_aarch64',
      '--python-version', PYTHON.name.replace('python', ''),
      '--only-binary', ':all:',
      '--no-compile',
      '--quiet',
      '--disable-pip-version-check',
    ],
    { stdio: ['ignore', 'ignore', 'inherit'] },
  );
}
