import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { DataStack } from '../lib/data-stack';
import { IngestStack } from '../lib/ingest-stack';

const app = new App({ context: { 'aws:cdk:bundling-stacks': [] } });
const env = { account: '123456789012', region: 'us-east-1' };
const { table } = new DataStack(app, 'TestData', { env });
const template = Template.fromStack(new IngestStack(app, 'TestIngest', { env, table }));

test('runs the handler on Python 3.14 with the settings it needs', () => {
  template.resourceCountIs('AWS::Lambda::Function', 1);
  template.hasResourceProperties('AWS::Lambda::Function', {
    Runtime: 'python3.14',
    Architectures: ['arm64'],
    Handler: 'tcg_ingest.handler.lambda_handler',
    MemorySize: 512,
    Timeout: 300,
    Environment: {
      Variables: { TABLE_NAME: Match.anyValue(), TRACKED_SETS_PATH: 'tracked_sets.json' },
    },
  });
});

test('runs at 21:00 and 23:00 UTC', () => {
  template.resourceCountIs('AWS::Events::Rule', 1);
  template.hasResourceProperties('AWS::Events::Rule', {
    ScheduleExpression: 'cron(0 21,23 * * ? *)',
    State: 'ENABLED',
  });
});

test('retries twice, then sends the failure to the topic', () => {
  template.hasResourceProperties('AWS::Lambda::EventInvokeConfig', {
    MaximumRetryAttempts: 2,
    DestinationConfig: {
      OnFailure: { Destination: { Ref: Match.stringLikeRegexp('^Failures') } },
    },
  });
});

test('can use only four table actions, on this table, and publish failures', () => {
  const policies = Object.values(template.findResources('AWS::IAM::Policy'));
  const statements = policies.flatMap((p) => p.Properties.PolicyDocument.Statement);
  const actions = statements.flatMap((s) => s.Action).sort();
  expect(actions).toEqual([
    'dynamodb:BatchGetItem',
    'dynamodb:BatchWriteItem',
    'dynamodb:GetItem',
    'dynamodb:PutItem',
    'sns:Publish',
  ]);
  expect(statements.flatMap((s) => s.Resource)).not.toContain('*');
});

test('keeps logs for a month', () => {
  template.hasResourceProperties('AWS::Logs::LogGroup', { RetentionInDays: 30 });
});
