import { readFileSync } from 'node:fs';
import * as path from 'node:path';
import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { ApiStack } from '../lib/api-stack';
import { DataStack } from '../lib/data-stack';

const app = new App({ context: { 'aws:cdk:bundling-stacks': [] } });
const env = { account: '123456789012', region: 'us-east-1' };
const { table } = new DataStack(app, 'TestData', { env });
const template = Template.fromStack(new ApiStack(app, 'TestApi', { env, table }));

test('runs the handler on Python 3.14 with the settings it needs', () => {
  template.resourceCountIs('AWS::Lambda::Function', 1);
  template.hasResourceProperties('AWS::Lambda::Function', {
    Runtime: 'python3.14',
    Architectures: ['arm64'],
    Handler: 'tcg_api.handler.lambda_handler',
    MemorySize: 512,
    Timeout: 10,
    Environment: { Variables: { TABLE_NAME: Match.anyValue() } },
  });
});

test('can only read, and only from this table', () => {
  const policies = Object.values(template.findResources('AWS::IAM::Policy'));
  const statements = policies.flatMap((p) => p.Properties.PolicyDocument.Statement);
  expect(statements.flatMap((s) => s.Action).sort()).toEqual([
    'dynamodb:GetItem',
    'dynamodb:Query',
  ]);
  expect(statements.flatMap((s) => s.Resource)).not.toContain('*');
});

test('has the same routes as the handler', () => {
  const file = path.join(__dirname, '../../functions/api/tcg_api/handler.py');
  const inHandler = [...readFileSync(file, 'utf8').matchAll(/^ {4}"(GET \/api\/.*)": /gm)];
  const routes = Object.values(template.findResources('AWS::ApiGatewayV2::Route'));
  expect(routes).toHaveLength(5);
  expect(routes.map((r) => r.Properties.RouteKey).sort()).toEqual(
    inHandler.map((match) => match[1]).sort(),
  );
});

test('limits how many requests it accepts', () => {
  template.resourceCountIs('AWS::ApiGatewayV2::Stage', 1);
  template.hasResourceProperties('AWS::ApiGatewayV2::Stage', {
    StageName: '$default',
    AutoDeploy: true,
    DefaultRouteSettings: { ThrottlingRateLimit: 10, ThrottlingBurstLimit: 20 },
  });
});

test('keeps logs for a month', () => {
  template.hasResourceProperties('AWS::Logs::LogGroup', { RetentionInDays: 30 });
});
